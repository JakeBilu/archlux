# SPDX-License-Identifier: MIT
"""Metric planar bundle adjustment and matched matte patch calibration.

Positions are in mm, Z up. Zero yaw faces +Y, positive yaw turns toward
-X, positive pitch looks up and positive roll lowers camera right. Image
coordinates start at the top left. Plane equations use unit n, n @ X = d.
Install the metrology extra for the solver. Patch matching needs only Pillow
and NumPy.
"""

from __future__ import annotations

import math
import re
from enum import Enum
from itertools import combinations

import numpy as np


class ProvenanceTier(str, Enum):
    MEASURED = "measured"
    DERIVED = "derived"
    ASSUMED = "assumed"


def _vector(values, size):
    array = np.asarray(values, dtype=float)
    if array.shape != (size,) or not np.isfinite(array).all():
        raise ValueError(f"Expected {size} finite coordinates")
    return array


def _positive(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Expected a positive finite measurement or uncertainty")
    return value


def _unit(v):
    return v / _positive(np.linalg.norm(v))


def _check_anchors(config):
    """Check both direct and indirect uses before fitting or pose initialization."""
    endpoints = set()
    referenced = set()
    proposed = re.compile(
        r"(?<![a-z])c[.\s]*h(?![a-z])|proposed[\s_-]*(?:plaster(?:board)?[\s_-]*)?ceiling",
        re.IGNORECASE,
    )
    error = "STRICT BAN: proposed plasterboard CH notes cannot be used as vertical structural video anchors"
    for a in config.get("scale_anchors", []):
        if proposed.search(f"{a.get('source', '')} {a.get('notes', '')}"):
            raise ValueError(error)
        endpoints.update((a.get("p1"), a.get("p2")))
        referenced.add(a.get("surface"))
    for p in config.get("points", []):
        if p["id"] in endpoints or "known_xyz_mm" in p:
            referenced.update(p.get("on_surfaces", []))
    for name, plane in config.get("surfaces", {}).items():
        description = " ".join([name, *(str(plane.get(k, "")) for k in ("name", "source", "notes"))])
        if proposed.search(description) and (
            plane.get("fixed") or plane.get("scale_anchor") or plane.get("as_scale_anchor") or name in referenced
        ):
            raise ValueError(error)


def _plane_seed(kind, spec):
    if kind == "ground":
        return [0.0]
    if kind == "level":
        return _vector([spec["z_mm"]], 1)
    if kind == "vertical":
        start = _vector(spec["from"], 2)
        dx, dy = _vector(spec["to"], 2) - start
        n = _unit(np.array([-dy, dx]))
        return [math.atan2(n[1], n[0]), n @ start]
    if kind != "sloped":
        raise ValueError(f"Unknown plane type {kind}")
    if "pitch_ratio" in spec:
        origin = _vector(spec["origin_mm"], 3)
        az = float(spec.get("azimuth_rad", 0))
        slope = spec["pitch_ratio"]
        if isinstance(slope, (list, tuple)):
            slope = slope[0] / _positive(slope[1])
        n = _unit(np.array([-slope * math.cos(az), -slope * math.sin(az), 1.0]))
    else:
        seeds = spec.get("seed_points", spec.get("points"))
        if seeds is None:
            raise ValueError("A sloped plane needs three seed_points or a pitch_ratio")
        a, b, c = [_vector(p, 3) for p in seeds]
        origin = a
        n = _unit(np.cross(b - a, c - a))
    return [math.atan2(n[1], n[0]), math.asin(n[2]), n @ origin]


def _plane_equation(params):
    if len(params) == 1:
        return [0.0, 0.0, 1.0, params[0]]
    az = params[0]
    el = params[1] if len(params) == 3 else 0.0
    return [math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el), params[-1]]


class _Landmark:
    """Keep a constant coordinate chart as the incident planes move.

    Eliminate the coordinates with the largest initial minor. A corner
    therefore has no free coordinates and an edge has just one.
    """

    def __init__(self, point, planes):
        self.names = tuple(point.get("on_surfaces", ()))
        self.obs = {cam: _vector(uv, 2) for cam, uv in point["observations"].items()}
        self.seed = None
        self.known = "known_xyz_mm" in point
        coords = point.get("known_xyz_mm", point.get("xyz_mm", point.get("initial_xyz_mm")))
        if coords is not None:
            self.seed = _vector(coords, 3)
        if self.known and self.names:
            raise ValueError("Use xyz_mm as a seed for incident points and known_xyz_mm for independent control")
        if len(self.names) > 3:
            raise ValueError("At most three incident planes per point")
        if self.names:
            A = np.array([planes[n][:3] for n in self.names])
            self.dependent = max(combinations(range(3), len(A)), key=lambda cols: abs(np.linalg.det(A[:, cols])))
            if abs(np.linalg.det(A[:, self.dependent])) < 1e-9:
                raise ValueError(f"Dependent planes at {point['id']}")
        else:
            self.dependent = ()
        self.free = [i for i in range(3) if i not in self.dependent]
        if not self.free:
            self.seed = self.position(planes, [])

    def position(self, planes, coords):
        if self.known:
            return self.seed
        if not self.names:
            return np.asarray(coords)
        A = np.array([planes[n] for n in self.names])
        xyz = np.empty(3)
        xyz[self.free] = coords
        xyz[list(self.dependent)] = np.linalg.solve(A[:, self.dependent], A[:, 3] - A[:, self.free] @ coords)
        return xyz

    def initialize(self, planes, rays):
        if self.seed is not None:
            return self.seed[self.free]
        if not rays:
            raise ValueError("An unobserved landmark needs an initial xyz_mm")
        # Minimize perpendicular distances to observed rays in the affine chart.
        origin = self.position(planes, np.zeros(len(self.free)))
        basis = np.column_stack([self.position(planes, e) - origin for e in np.eye(len(self.free))])
        projectors = np.array([np.eye(3) - np.outer(ray, ray) for _, ray in rays])
        A = np.vstack(projectors @ basis)
        b = np.concatenate([M @ (center - origin) for M, (center, _) in zip(projectors, rays)])
        coords, _, rank, _ = np.linalg.lstsq(A, b, rcond=1e-9)
        if rank < len(self.free):
            # Depth is unobservable. Start in front of the camera and flag the span.
            center, ray = rays[0]
            coords = (center + 3000 * ray)[self.free]
        return coords


def _camera_rotation(angles_deg):
    yaw, pitch, roll = np.radians(_vector(angles_deg, 3))
    forward = np.array([-math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), math.sin(pitch)])
    right = np.array([math.cos(yaw), math.sin(yaw), 0])
    down = np.cross(forward, right)
    c, s = math.cos(roll), math.sin(roll)
    return np.array([c * right + s * down, c * down - s * right, forward])


def _initial_pose(camera, points, K, distortion):
    import cv2

    if "pos" in camera:
        R = _camera_rotation(camera.get("angles_deg", [0, 0, 0]))
        return _vector(camera["pos"], 3), cv2.Rodrigues(R)[0].ravel()
    key = camera["id"]
    controls = [(p.seed, p.obs[key]) for p in points.values() if p.seed is not None and key in p.obs]
    if len(controls) < 4:
        raise ValueError(f"{key} needs a pose or at least four visible 3D control points")
    world, pixels = map(np.array, zip(*controls))
    if np.linalg.matrix_rank(world - world.mean(axis=0)) < 2:
        raise ValueError(f"Collinear controls for {key}")
    try:
        ok, rotation, t = cv2.solvePnP(world, pixels, K, distortion, flags=cv2.SOLVEPNP_SQPNP)
        if not ok:
            raise ValueError(f"Cannot initialize pose for {key}")
        rotation, t = cv2.solvePnPRefineLM(world, pixels, K, distortion, rotation, t)
    except cv2.error as exc:
        raise ValueError(f"Invalid control geometry for {key}") from exc
    R = cv2.Rodrigues(rotation)[0]
    if np.any(world @ R[2] + t.ravel()[2] <= 0):
        raise ValueError(f"Control points behind camera {key}")
    return -R.T @ t.ravel(), rotation.ravel()


class _Camera:
    def __init__(self, spec, points, allocate, sigma):
        import cv2

        self.center = _vector(spec["image_size"], 2) / 2
        if min(self.center) <= 0:
            raise ValueError("Invalid image dimensions")
        if "focal_px" in spec:
            f = _positive(spec["focal_px"])
        else:
            hfov = _positive(spec["hfov_deg"])
            if hfov >= 180:
                raise ValueError("Invalid horizontal field of view")
            f = self.center[0] / math.tan(math.radians(hfov / 2))
        k = float(spec.get("k1", 0))
        K = np.diag([f, f, 1.0])
        K[:2, 2] = self.center
        distortion = _vector([k, 0, 0, 0], 4)
        pos, r = _initial_pose(spec, points, K, distortion)
        self.pose = allocate([*pos, *r])
        self.intrinsics = np.array([f, k])
        self.active = None
        if not spec.get("fixed_intrinsics", False):
            self.active = allocate([0.0, 0.0])
            self.prior = [_positive(spec.get("focal_sigma_px", f * 0.1)), _positive(spec.get("k1_sigma", 0.1))]
        self.indices = [i for i, p in enumerate(points.values()) if spec["id"] in p.obs]
        self.pixels = np.array([p.obs[spec["id"]] for p in points.values() if spec["id"] in p.obs])
        if not self.indices:
            raise ValueError("Camera has no observations")
        self.sigma = _positive(spec.get("obs_sigma_px", sigma))
        rays = cv2.undistortPoints(self.pixels.reshape(-1, 1, 2), K, distortion).reshape(-1, 2)
        R = cv2.Rodrigues(r)[0]
        self.rays = {i: (pos, _unit(np.r_[uv, 1.0] @ R)) for i, uv in zip(self.indices, rays)}

    def model(self, x):
        import cv2

        pose = x[self.pose]
        R = cv2.Rodrigues(pose[3:])[0]
        f, k = self.intrinsics
        if self.active is not None:
            log_ratio, delta_k = x[self.active]
            f *= math.exp(log_ratio)
            k += delta_k
        return pose[:3], R, f, k

    def errors(self, x, xyz):
        pos, R, f, k = self.model(x)
        local = (xyz[self.indices] - pos) @ R.T
        uv = local[:, :2] / np.maximum(local[:, 2:], 1e-6)
        pixels = self.center + f * uv * (1 + k * np.sum(uv**2, axis=1, keepdims=True))
        return pixels - self.pixels


def _distance(delta, axis):
    if axis == "vertical":
        return abs(delta[2])
    if axis == "horizontal":
        return np.linalg.norm(delta[:2])
    if axis == "3d":
        return np.linalg.norm(delta)
    raise ValueError(f"Unknown distance axis {axis}")


def _parallax(xyz, centers):
    rays = [_unit(xyz - center) for center in centers]
    return max((math.degrees(math.acos(np.clip(a @ b, -1, 1))) for a, b in combinations(rays, 2)), default=0.0)


def _classify(measured, supported, sigma, index):
    if measured:
        return ProvenanceTier.MEASURED, False, ""
    if not supported:
        return ProvenanceTier.ASSUMED, True, "[MANDATORY LASER CHECK BEFORE FABRICATION]"
    check = sigma > 15
    return ProvenanceTier.DERIVED, check, f"[P{index} FIELD-VERIFY ±{math.ceil(sigma)} mm]" if check else ""


def _covariance(fit):
    # SVD computes the damped inverse of J.T @ J without squaring its condition number.
    m, n = fit.jac.shape
    _, singular, vt = np.linalg.svd(fit.jac, full_matrices=m < n)
    rank = int(np.count_nonzero(singular > singular[0] * 1e-10))
    dof = max(1, m - rank)
    variance = max(1.0, float(fit.fun @ fit.fun) / dof)
    weights = variance / (np.pad(singular, (0, n - len(singular))) ** 2 + 1e-12)
    return (vt.T * weights) @ vt, vt[rank:], dof


class MultiViewPlanarSolver:
    """Call MultiViewPlanarSolver(config).solve() for a JSON-compatible report.

    Use surface type ground, vertical (from/to), level (z_mm) or sloped
    (seed_points or origin_mm + pitch_ratio rising along azimuth_rad).
    Only fixed planes, ground and known_xyz_mm controls are held constant.
    xyz_mm is a seed. Three-plane corners supply automatic pose controls.
    Intrinsics can be fixed or fitted with focal_sigma_px and k1_sigma priors.
    """

    def __init__(self, config):
        _check_anchors(config)
        self.queries = config["queries"]
        self.initial = []
        self.planes = {}
        for name, spec in config.get("surfaces", {}).items():
            kind = spec.get("type", spec.get("kind", name))
            seed = _plane_seed(kind, spec)
            if not np.isfinite(seed).all():
                raise ValueError(f"Nonfinite plane {name}")
            self.planes[name] = seed if kind == "ground" or spec.get("fixed") else self._allocate(seed)
        planes = self._equations(np.array(self.initial))
        self.points = {p["id"]: _Landmark(p, planes) for p in config["points"]}
        self.index = {key: i for i, key in enumerate(self.points)}
        if len(self.points) != len(config["points"]):
            raise ValueError("Duplicate point id")
        for q in self.queries:
            if q["p1"] == q["p2"] or q.get("axis", "3d") not in {"horizontal", "vertical", "3d"}:
                raise ValueError("A span needs two different points and a valid axis")
        self.anchors = []
        for a in config.get("scale_anchors", []):
            if a["source"] not in {"laser", "tile_pitch"} or a["p1"] == a["p2"]:
                raise ValueError("Use a physical laser or tile_pitch distance between different points")
            self.anchors.append(
                (
                    self.index[a["p1"]],
                    self.index[a["p2"]],
                    _positive(a["distance_mm"]),
                    _positive(a["sigma_mm"]),
                    a["source"],
                )
            )
        if not self.anchors:
            raise ValueError("At least one physical scale anchor is required")
        specs = config["cameras"]
        if len({cam["id"] for cam in specs}) != len(specs) or len(specs) < 2:
            raise ValueError("At least two distinct camera IDs required")
        sigma = _positive(config.get("obs_sigma_px", 1.5))
        self.cameras = {cam["id"]: _Camera(cam, self.points, self._allocate, sigma) for cam in specs}
        for i, p in enumerate(self.points.values()):
            rays = [self.cameras[key].rays[i] for key in p.obs]
            p.params = self._allocate([] if p.known else p.initialize(planes, rays))

    def _allocate(self, values):
        start = len(self.initial)
        self.initial.extend(values)
        return slice(start, len(self.initial))

    def _equations(self, x):
        return {key: _plane_equation(x[v] if isinstance(v, slice) else v) for key, v in self.planes.items()}

    def _positions(self, x):
        equations = self._equations(x)
        return np.array([p.position(equations, x[p.params]) for p in self.points.values()])

    def _residuals(self, x):
        xyz = self._positions(x)
        rows = [(cam.errors(x, xyz) / cam.sigma).ravel() for cam in self.cameras.values()]
        for cam in self.cameras.values():
            if cam.active is not None:
                rows.append((np.array(cam.model(x)[2:]) - cam.intrinsics) / cam.prior)
        rows.append([(np.linalg.norm(xyz[i] - xyz[j]) - d) / s for i, j, d, s, _ in self.anchors])
        return np.concatenate(rows)

    def _spans(self, x):
        xyz = self._positions(x)
        return np.array(
            [
                _distance(xyz[self.index[q["p1"]]] - xyz[self.index[q["p2"]]], q.get("axis", "3d"))
                for q in self.queries
            ]
        )

    def _gradients(self, x):
        gradients = np.zeros((len(self.queries), len(x)))
        for i in range(len(x)):
            step = 1e-6 * max(abs(x[i]), 1.0)
            plus, minus = x.copy(), x.copy()
            plus[i] += step
            minus[i] -= step
            gradients[:, i] = (self._spans(plus) - self._spans(minus)) / (2 * step)
        return gradients

    def _anchored_points(self):
        # Do not transfer metric scale to an independent group of frames.
        reached = {i for a in self.anchors for i in a[:2]}
        while True:
            count = len(reached)
            for cam in self.cameras.values():
                if reached.intersection(cam.indices):
                    reached.update(cam.indices)
            if len(reached) == count:
                return reached

    def solve(self):
        from scipy.optimize import least_squares

        # A tight Huber threshold at a rough pose can discard the curvature
        # of every observation of a camera. Establish the basin first, then
        # refit at one standard deviation for estimation and covariance.
        start = np.array(self.initial)
        scale = np.percentile(np.abs(self._residuals(start)), 90)
        if scale > 2:
            start = least_squares(
                self._residuals, start, x_scale="jac", loss="huber", f_scale=scale, max_nfev=30
            ).x
        fit = least_squares(self._residuals, start, x_scale="jac", loss="huber", max_nfev=500)
        x = fit.x
        xyz = self._positions(x)
        models = {key: cam.model(x) for key, cam in self.cameras.items()}
        for key, (pos, R, _, _) in models.items():
            if np.any((xyz[self.cameras[key].indices] - pos) @ R[2] <= 0):
                raise ValueError(f"Landmarks behind camera {key}")
        errors = np.vstack([cam.errors(x, xyz) for cam in self.cameras.values()])
        rmse = float(np.sqrt(np.mean(np.sum(errors**2, axis=1))))
        covariance, nullspace, dof = _covariance(fit)
        anchored = self._anchored_points()
        angles = [_parallax(xyz[i], [models[c][0] for c in p.obs]) for i, p in enumerate(self.points.values())]
        results = []
        for q, value, g in zip(self.queries, self._spans(x), self._gradients(x)):
            i, j = self.index[q["p1"]], self.index[q["p2"]]
            sigma = math.sqrt(max(0, float(g @ covariance @ g)))
            angle = min(angles[i], angles[j])
            measured = any(
                {i, j} == {a, b} and src == "laser" and s <= 5 for a, b, _, s, src in self.anchors
            ) and math.isclose(value, np.linalg.norm(xyz[i] - xyz[j]), abs_tol=1e-6)
            supported = (
                fit.success
                and rmse <= 3.5
                and angle >= 8
                and {i, j} <= anchored
                and np.linalg.norm(nullspace @ g) < 1e-6
            )
            tier, check, tag = _classify(measured, supported, sigma, len(results) + 1)
            results.append(
                {
                    "id": q["id"],
                    "label": q.get("label", q["id"]),
                    "axis": q.get("axis", "3d"),
                    "value_mm": float(value),
                    "sigma_mm": sigma,
                    "ci95_mm": 1.96 * sigma,
                    "max_parallax_deg": angle,
                    "provenance": tier.value,
                    "field_verify_required": check,
                    "tag": tag,
                }
            )
        return {
            "mode": "multiview_planar_ba",
            "converged": bool(fit.success),
            "rmse_px": rmse,
            "dof": dof,
            "cameras": {
                k: {"pos": c.tolist(), "world_to_camera": R.tolist(), "focal_px": float(f), "k1": float(d)}
                for k, (c, R, f, d) in models.items()
            },
            "planes": {k: np.asarray(v).tolist() for k, v in self._equations(x).items()},
            "points_mm": {k: xyz[i].tolist() for k, i in self.index.items()},
            "queries": results,
        }


_LUMA = np.array([0.2126, 0.7152, 0.0722])


def _patch(path, box):
    from PIL import Image

    with Image.open(path) as image:
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height):
            raise ValueError("Patch must be inside the image")
        srgb = np.asarray(image.crop(box).convert("RGB"), dtype=float) / 255
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    matte = linear[(linear @ _LUMA >= 0.02) & (linear.max(axis=-1) <= 0.82)]
    if not len(matte):
        raise ValueError("No usable matte pixels in patch")
    rgb = np.median(matte, axis=0)
    if np.any(rgb <= 0):
        raise ValueError("Chromaticity requires nonzero median channels")
    return rgb


def calibrate_surface_albedo(config, max_albedo=0.76, *, current_albedo_rgb=None):
    """Estimate tint and exposure separately, weighting each pair equally.

    Positive EV means a brighter video. Apply only the green-normalized tint
    to reflectance, preserving hue when limiting the peak. Without an input
    albedo, use the median render patch as a relative starting estimate.
    """
    if isinstance(config, list):
        config = {"pairs": config}
    if current_albedo_rgb is None:
        current_albedo_rgb = config.get("current_albedo_rgb")
    ceiling = _positive(max_albedo)
    if ceiling > 1 or not config.get("pairs"):
        raise ValueError("Provide matched patches and a reflectance limit in (0, 1]")
    multipliers, deltas, renders = [], [], []
    for pair in config["pairs"]:
        video = _patch(pair["video_frame"], pair["video_box"])
        render = _patch(pair["render_image"], pair["render_box"])
        multipliers.append((video / video[1]) / (render / render[1]))
        deltas.append(math.log2((video @ _LUMA) / (render @ _LUMA)))
        renders.append(render)
    tint = np.median(multipliers, axis=0)
    base = _vector(np.median(renders, axis=0) if current_albedo_rgb is None else current_albedo_rgb, 3)
    if min(base) < 0 or max(base) > 1:
        raise ValueError("Linear albedo must be in [0, 1]")
    rgb = base * tint
    clamped = bool(rgb.max() > ceiling)
    if clamped:
        rgb = rgb / rgb.max() * ceiling
    return {
        "mode": "albedo_patch_calib",
        "name": config.get("name", ""),
        "chromaticity_rgb_multiplier": tint.tolist(),
        "exposure_delta_ev": float(np.median(deltas)),
        "recommended_linear_albedo_rgb": rgb.tolist(),
        "clamped_to_076": clamped and ceiling == 0.76,
        "max_albedo": ceiling,
        "clamped": clamped,
    }
