# Room physics and project readiness

Use the [Studio Cockpit](studio_cockpit.html) to see which room needs attention. The [cooling lab](tropical_hvac_lab.html) and [acoustics lab](acoustics_lab.html) expose the individual assumptions. All three pages calculate locally. Save related HTML pages in the same directory to follow their links offline.

Start with a synthetic measurement set. Keep project measurements and reports outside the public repository.

```sh
archlux tropical-hvac --input docs/examples/tropical-hvac.json --out-json out/cooling.json
archlux acoustics --input docs/examples/acoustics.json --out-json out/decay.json
archlux audit-project --preset semi-d --out-manifest out/project.json
archlux audit-project --input out/project.json --out-json out/review.json --out-html out/review.html
```

## G43 · Tropical cooling

The [room example](examples/tropical-hvac.json) uses a 5.4 × 4.6 × 3.0 m bedroom at 3° N. At 15:30 local solar time on day 105, the west-facing example gives 4,058 W sensible and 859 W latent. With a 5% allowance, the total is 5.16 kW or 17,616 BTU/h. Change the main window to north and repeat the calculation to get 13,518 BTU/h with the other inputs held constant.

This is a steady-state design-hour estimate. Test multiple critical times and weather cases. Use a full hourly load study for equipment design, particularly for thermal storage, delayed solar gains and non-coincident loads. The [ASHRAE cooling-load chapter](https://handbook.ashrae.org/handbooks/f17/si/F17_Ch18/f17_ch18_si.aspx) describes the underlying load components and time-dependent methods.

### Inputs and assumptions

- Use room and pipe coordinates in millimetres, dimensions along X and Y, and Z increasing upward. Include exposed wall lengths only. Set `room.top_floor` for an exposed roof and substitute measured U-values in W/(m²·K). The roof increment represents a design assumption for solar heating.
- Choose a latitude from 1° to 5° N, a day of year and local apparent solar time. Supply direct normal and vertical diffuse irradiance in W/m². The model uses an east, north, up sun vector and eight outward façade directions. North and south exposures vary with season.
- A window may use `clear_6mm`, `tinted`, `low_e_double` or `solar_laminated`. Override `shgc` and `u_w_m2k` with tested values. SHGC measures the fraction of incident solar energy entering as heat. See the [US Department of Energy glazing guide](https://www.energy.gov/cmei/femp/purchasing-energy-efficient-residential-windows-doors-and-skylights).
- For a sunlit pane, shadow height equals projection × sun up component / direct incidence cosine, less the gap above the window. The model clips this to the pane height. Diffuse gain remains. Glass conduction uses U × area × temperature difference. Opaque wall area excludes the panes and uses a simplified sol-air increment with absorptance 0.45 and exterior transfer coefficient 20 W/(m²·K).
- Select `bedroom`, `living`, `office`, `training`, `wet_kitchen` or `dining` for the per-occupant loads. In `heat_gains`, enter lights, equipment and cooking as separate sensible watts. Enter process moisture in kg/h. Use measured outside air in L/s and separate infiltration in air changes per hour. Avoid counting one air source twice.
- The moisture model uses vapour pressure at 101.325 kPa, air density 1.18 kg/m³, specific heat 1,006 J/(kg·K) and latent heat 2,501 kJ/kg. Negative outdoor moisture increments receive zero credit. Estimated condensate in L/h follows the latent load before the design allowance.

### Capacity, throw and discharge

| Nominal HP | 1 | 1.5 | 2 | 2.5 | 3 | 3.5 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Example BTU/h | 9,300 | 12,500 | 18,000 | 23,000 | 28,000 | 32,000 | 36,000 | 46,000 |

HP denotes a market class. The lookup selects the first sample rating that covers the load and flags loads beyond the list for zoning review. Use `unit.rated_btu_h` and `unit.latent_capacity_w` when the model’s performance is known. The [Malaysian selection guide](https://store.apac.panasonic.com/my/how-to-choose-the-right-air-conditioner) gives examples of class selection. [ENERGY STAR](https://www.energystar.gov/products/room_air_conditioners) describes moisture problems with oversized units.

The project holds a unit below 90% of the selected load. Above 135%, a fixed-speed unit without dedicated dehumidification also triggers a hold. Oversized inverter or dry-capable choices trigger a review of minimum modulation and latent performance. These are screening thresholds.

Supply yaw starts at +X and increases counterclockwise. For each target height, the vertical spread and finite throw define an annular sector. G43 tests the closest point in that sector against the pillow, flame or fan disc. A cassette has four outlets 90° apart. Confirm actual throw data and safe appliance positions with the supplier.

Set `refrigerant.precharge_m` from the selected equipment within the 15–25 m example range. A longer run requires explicit charge confirmation and leaves a review note. Check total line length, lift and charge with the installer.

Provide ordered gravity drain stations and a zero-based destination index among approved connections. Every leg must fall at least 1:100, including a positive fall on vertical drops. A final drop cannot compensate for an earlier level section. Concealed runs require insulation. The gate checks the endpoint within 0.1 mm and warns of a nearer surveyed outlet in plan. Confirm trap details, pump transitions and local discharge permission before connecting. The [installation example](https://www.daikin.eu/content/dam/document-library/declaration-of-conformity/ac/sky-air/adeq-b/ADEQ-B_4PEN400886-1A_Installation%20manuals_English.pdf#page=8) illustrates gradient and insulation requirements for one equipment family.

## G44 · Acoustics

The [acoustic room](examples/acoustics.json) uses six bands in the order 125, 250, 500, 1,000, 2,000 and 4,000 Hz. Each face starts with one finish. A `patches` entry replaces its measured area on that face. Exposed upholstery contributes additional absorption. Override an illustrative spectrum using, for example, `"absorption": {"rug": [0.03, 0.10, 0.24, 0.38, 0.48, 0.54]}`. Substitute laboratory data for the actual mounting and construction. See [room absorption and reverberation](https://www.montana.edu/rmaher/eele217_sp13/reverberation_time.pdf).

For volume V, boundary area S, boundary absorption A and furniture absorption F, both predictions are returned for every band.

- Sabine decay in seconds is `0.161 V / (A + F)`.
- Eyring decay is `0.161 V / (−S ln(1 − A/S) + F)`.
- Zero absorption gives unbounded decay, encoded as JSON `null`. A completely absorbing boundary gives an Eyring limit of zero.

| Use | Target in every band |
| --- | --- |
| Bedroom, living, dining | 0.40–0.65 s |
| Office, boardroom, training | 0.45–0.60 s |
| Media, podcast | 0.25–0.40 s |

Choose `method` as `eyring` or `sabine`. The solver inverts both target bounds at each frequency, subtracts each replaced material’s contribution and respects the area left on each face. It reports minimum feasible areas for drapery, rug or PET-backed slats alone. It also solves a three-variable linear program for the smallest total added area. `null` means the target cannot be met on the available surfaces. Zero means the current room already meets that decay constraint.

For the bare porcelain example, the Eyring solution adds about 19.68 m² of rug and 16.20 m² of slats. Use the unrounded output and recheck fabrication increments. The east–west reflection path still needs work. Both opposing faces below mean absorption 0.15 over 500–2,000 Hz trigger a separate flutter finding. A diffuse-field estimate cannot locate individual reflections or room modes.

Office, boardroom and training checks use a 0.60 speech screening threshold. The unweighted proxy averages modulation transfer over 500–4,000 Hz and 14 modulation frequencies using the supplied signal-to-noise ratio. Formal STI assessment requires [IEC 60268-16](https://webstore.iec.ch/en/publication/26771).

### Partition privacy

Enter the entire partition and door opening including the undercut. Set `door` to `null` for an uninterrupted wall or `partition` to `null` to omit this check. Each solid surface contributes its net area times `10^(−rating/10)` to transmitted power. An undercut and the equivalent open bypass area `flanking_mm2` transmit at unity. A drop seal leaves its measured residual gap. The estimate is −10 log₁₀ of total transmitted power divided by gross area.

The 45-rated example wall, 900 mm door and 15 mm gap produce about 26.0 dB with the seal open and 38.0 dB at 0.5 mm residual. Override `wall_stc` and `door_stc` using tested ratings. This single-number approximation cannot certify a composite STC. Formal sound insulation classification uses frequency-dependent measurements, as described in [ASTM E413](https://store.astm.org/e0413-10.html).

## G45 · Multi-room manifest

| Synthetic input | Spaces | Initial status | Readiness | Review |
| --- | ---: | --- | ---: | --- |
| [2-Storey Tropical Semi-D](examples/project-semi-d.json) | 6 | PASS | 100.0% | All 25 gates pass |
| [Commercial Advisory Floor](examples/project-commercial.json) | 6 | WARN | 98.0% | Check the handrail against the applicable rules |
| [5-Bed Boutique Homestay](examples/project-homestay.json) | 10 | HOLD | 88.0% | Unverified hob template, open door gap, duct crossing a beam and cassette crossing the cove |

The [CAD, electrical and daylight guide](cad-db-daylight.md) covers G46–G48. The [plumbing, nesting and takeoff guide](plumbing-nesting-takeoff.md) covers G49–G51. The [roof, fire and structural guide](roof-fire-structure.md) covers G52–G54. The [accessibility, stairs and handover guide](accessibility-stairs-handover.md) covers G55–G57. The matrix has 25 rows. G45 is the derived coordination row.

A manifest contains `rooms` and an optional synthetic `preset` key. Remove `preset` for a measured project. Supply 1–100 rooms. Each room uses `kind`, `gates` and optional `coordination`. The engine numbers rooms and rejects additional project and room metadata. Omit a discipline that is outside the measured scope. A supplied but malformed gate blocks release.

Supported kinds are `site`, `entrance`, `kitchen`, `bathroom`, `bedroom`, `living`, `office`, `boardroom`, `training`, `lobby`, `pantry`, `dining`, `media`, `porch`, `studio` and `service`. Each gate takes its usual measurement object inline. G33 has two nested objects, `plan` and `options`. The house and homestay include two simplified print levels, each with a perimeter, partitions and a circulation strip. The advisory floor has one print level. These massing models illustrate tiling and registration. G38 takes the shop-sheet parameters and verifies the compiled drawing. No nested input filenames are needed.

| Input keys | Measurement guide |
| --- | --- |
| `G33` model and `G34` kitchen | [Fabrication](fabrication.md) |
| `G35` wet area, `G36` wardrobe, `G37` cove, `G38` shop sheet | [Interior construction](craft-suite.md) |
| `G39` quantities, `G40` stair and façade, `G41` cameras, `G42` entrance | [Site coordination](landed-site.md) |
| `G43` cooling and `G44` acoustics | [Cooling example](examples/tropical-hvac.json) and [acoustics example](examples/acoustics.json) |
| `G46` drawing, `G47` board and `G48` daylight | [CAD](examples/dxf-cad.json), [electrical](examples/db-panel.json) and [daylight](examples/daylight-glare.json) |
| `G49` plumbing, `G50` sheet nesting and `G51` physical takeoff | [Plumbing](examples/sanitary-plumbing.json), [cutlist](examples/sheet-nesting.json) and [schedule](examples/quantity-takeoff.json) |
| `G52` roof, `G53` escape and `G54` renovation | [Roof](examples/roof-stormwater-pv.json), [fire](examples/fire-egress.json) and [structure](examples/structural-screening.json) |
| `G55` access, `G56` stairs and `G57` handover | [Rooms](examples/accessibility.json), [flight](examples/staircase.json) and [pins](examples/handover-punchlist.json) |

To combine two measured inputs programmatically, put them in the same room using one local coordinate system.

```python
import json
from pathlib import Path
from archlux import compile_project_audit

examples = Path("docs/examples")
gates = {
    "G43": json.loads((examples / "tropical-hvac.json").read_text(encoding="utf-8")),
    "G44": json.loads((examples / "acoustics.json").read_text(encoding="utf-8")),
}
manifest = {"rooms": [{"kind": "bedroom", "gates": gates}]}
report = compile_project_audit(manifest, out_json="out/room.json", out_html="out/room.html")
assert report["metrics"]["gates_run"] == 3
```

### Shared geometry

Use the same XYZ origin in millimetres for the gates in each room. G45 derives the following checks where the measurements are present.

- G37 and G43 compare cassette width against both cove strips and reconcile the ceiling level, body depth, room span and spare plenum.
- G41 and G43 reconcile the plan bounds and ceiling, then test the cassette rectangle and active throw against each fan disc. A camera sightline across a blade sweep remains an open issue.
- G43, G44 and G48 compare all three room dimensions with a 0.1 mm tolerance. A daylight grid checked against a different thermal or acoustic room is held for review.
- A G34 room may provide `coordination.hood_ducts_mm` and `coordination.beams_mm`. Each list contains axis-aligned solids in `[xmin, ymin, zmin, xmax, ymax, zmax]` order. Positive overlap on all three axes is a clash. Face contact passes this geometric test. Include insulation, installation and maintenance space in the surveyed envelopes.

The project matrix includes a measurement summary per active room. G45 also records each shared test under `measurements` with the observed value, threshold and result. The cockpit’s duct graphic shows how far the duct must move vertically to clear the underside of the beam. The JSON overlap test reports the smallest common thickness along any axis. These quantities differ for a duct fully inside the beam depth.

### Scoring and verification

A gate takes its worst declared room status. PASS earns 1, WARN earns 0.5 and HOLD earns 0. NA gates are excluded. A warning alone returns exit 0. A hold returns exit 1 and the CLI still writes the requested JSON and printable HTML for a valid manifest. Invalid project structure returns an error without a printable scorecard. Review missing disciplines before issue.

The browser uses embedded results for each discrete room option and recalculates the two movable geometries and the score locally. The three templates contain synthetic dimensions. Export the current manifest to rerun the Python engines on the actual inputs. Lab links open standalone examples. They do not transmit the project.

The 150 ms performance target applies to an in-process `audit_project` call on the supplied projects. It excludes interpreter startup, file operations and printing. Duplicate specifications reuse results within one call. There is no retained project cache. Larger print meshes, camera polygons and additional unique rooms increase work. For a local measurement, run the following from a checkout.

```python
from statistics import median
from time import perf_counter
from archlux import PROJECT_PRESETS, audit_project, demo_project_manifest

for preset in PROJECT_PRESETS:
    spec = demo_project_manifest(preset)
    durations = []
    for _ in range(20):
        start = perf_counter()
        result = audit_project(spec)
        durations.append((perf_counter() - start) * 1000)
        assert result["metrics"]["gates_run"] == 16
    print(preset, result["status"], "median ms", median(durations), "max ms", max(durations))
```

Regenerate the standalone pages from source with `python -m scripts.build_craft_labs` followed by `python -m scripts.build_studio_cockpit`. The regression suite compares browser exports to fresh Python audits.

### Publishing the static site

The [Pages workflow](https://github.com/JakeBilu/archlux/blob/main/.github/workflows/pages.yml) checks the static resources, uploads `docs/` once and passes that exact artifact ID to a separate deployment job. It uses the [GitHub Pages deployment API](https://docs.github.com/en/rest/pages/pages#create-a-github-pages-deployment) with the commit SHA and the job’s short-lived identity. The deployment job has only Pages and identity-token write permissions. It checks completion and cancels a timed-out deployment. The browser pages require no GitHub credentials.
