# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-06

### Added
- **NPC mode (Experimental)** — Convert VRM/.blend models into GMod NPCs (Citizen Male/Female, Combine Soldier, Metropolice, Zombie / Fast Zombie / Poison Zombie / Zombine), with automatic NPC spawn-menu Lua registration and optional zombie torso dismemberment model generation
- **Ultra-About / 超アバウト mode (Experimental)** — Auto-rig non-humanoid 3D meshes (`RIGID`, `SEMI_AUTO`, `MANUAL`) into playable GMod playermodels without a humanoid armature
- **Automatic special shader conversion** — Converts VRM MToon, lilToon, and MMD material node setups to standard Principled BSDF automatically before texture extraction
- **Advanced VMT material settings & presets** — Parametric VMT generator (`VertexLitGeneric` / `UnlitGeneric`) with per-material UI controls
- **Modular 7-panel UI & standalone step operators** — Split sidebar into dedicated sub-panels (`Main`, `Paths`, `Weight Paint`, `Flex`, `Material`, `Advanced Material`, `Diagnostics`) and added standalone operators for Material Setup, A-Pose, Texture Scan, and SMD Export
- **Large VRM stabilization options**:
  - Optional mesh decimation (`use_decimate`, OFF by default; recommended for very high-poly models)
  - Automatic fallback assignment of unweighted vertices to the nearest ValveBiped bone (`bone_remap` + `mesh_prepare`)
  - Configurable `studiomdl.exe` compile timeout in Add-on Preferences (default 600s)
  - Proportion Trick bone-length ratio anomaly warnings in post-conversion diagnostics
  - Automatic texture downscaling before VTF conversion (`texture_max_size`, default 1024px, 0 to disable)
- **Enhanced `studiomdl` diagnostics** — Automatic Japanese explanations for common Source Engine compile errors

### Fixed
- Fixed Blender 4.2+ / 5.x Extension format `AddonPreferences` lookup (`KeyError: 'bl_ext'`) across operators and UI panels
- Fixed zombie NPC torso model post-compile file copy path

## [0.1.0] - 2026-03-27

### Added
- Initial public release
- Full 8-step conversion pipeline (VRM → GMod playermodel)
- VRM bone → ValveBiped remapping (68 bones)
- Mesh preparation with auto-combine, triangulation, and scale conversion
- A-pose conversion (T-pose → Source Engine A-pose)
- SMD/VTA export with flex animation support
- Proportion Trick (projected skeleton method)
- Smart material conversion with 3-tier texture fallback
- Physics model auto-generation (17 collision boxes)
- QC file generation with studiomdl compilation
- Lua playermodel registration file generation
- Flex/expression system with 96+ controller support
- Shape Key auto-detection with VRM standard expression mapping
- Post-conversion diagnostics (bone completeness, hierarchy, proportions, weights)
- Male/Female body type support
- Finger weight simplification (SIMPLE/DETAILED/FROZEN modes)
- Target height scaling
- Batch conversion via CLI
- Pure Python VTF writer fallback (no VTFCmd dependency required)
- Material texture override UI
