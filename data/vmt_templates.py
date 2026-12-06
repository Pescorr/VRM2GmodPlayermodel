"""Parametric VMT (Valve Material Type) generator for Source Engine materials.

Replaces the old hardcoded template strings with a dynamic builder that
reads per-material properties from the UI (Phase 2: Advanced Material Settings).
"""


def generate_vmt(texture_name: str, cdmaterials: str,
                 alpha_mode: str = "OPAQUE",
                 has_normal: bool = False,
                 normal_name: str = "",
                 has_emission: bool = False,
                 emission_name: str = "",
                 properties: dict | None = None) -> str:
    """Generate a VMT file content string.

    Args:
        texture_name: Base texture name (without extension)
        cdmaterials: Material path relative to materials/ folder
        alpha_mode: "OPAQUE", "MASK", or "BLEND"
        has_normal: Whether a normal map exists
        normal_name: Normal map texture name
        has_emission: Whether an emission texture exists
        emission_name: Emission texture name
        properties: Optional dict of advanced VMT properties from UI.
                    If None, sensible defaults are used.

    Returns:
        Complete VMT file content as a string.
    """
    props = properties or {}
    shader = props.get('shader', 'VertexLitGeneric')

    lines: list[str] = [f'"{shader}"', '{']

    def add(key: str, value: str) -> None:
        # Consistent 18-char padding for key column
        lines.append(f'    {key:<18s} "{value}"')

    # ── Base texture (always present) ──
    add("$basetexture", f"{cdmaterials}/{texture_name}")

    # ── Normal / bump map ──
    if has_normal and normal_name:
        add("$bumpmap", f"{cdmaterials}/{normal_name}")

    # ── Self-illumination ──
    # Enabled if: explicit UI toggle OR emission texture detected
    use_selfillum = props.get('use_selfillum', False)
    has_emission_tex = has_emission and bool(emission_name)
    if use_selfillum or has_emission_tex:
        add("$selfillum", "1")
        if has_emission_tex:
            add("$selfillummask", f"{cdmaterials}/{emission_name}")
        tint = props.get('selfillum_tint')
        if tint and tuple(tint) != (1.0, 1.0, 1.0):
            add("$selfillumtint",
                f"[{tint[0]:.2f} {tint[1]:.2f} {tint[2]:.2f}]")

    # ── Model flag (always for model materials) ──
    add("$model", "1")

    # ── Shader-specific properties ──
    if shader == 'VertexLitGeneric':
        # Phong (specular / shininess)
        use_phong = props.get('use_phong', True)
        if use_phong:
            add("$phong", "1")
            boost = props.get('phong_boost', 1.5)
            exponent = props.get('phong_exponent', 25)
            # Format: boost as float, exponent as integer
            add("$phongboost", f"{boost:.1f}" if boost != int(boost)
                else f"{int(boost)}")
            add("$phongexponent", str(int(exponent)))

        # Half-lambert diffuse
        if props.get('use_halflambert', True):
            add("$halflambert", "1")

        # Environment map (reflection)
        if props.get('use_envmap', False):
            add("$envmap", "env_cubemap")
            tint = props.get('envmap_tint', (0.3, 0.3, 0.3))
            add("$envmaptint",
                f"[{tint[0]:.2f} {tint[1]:.2f} {tint[2]:.2f}]")

        # Rim light
        if props.get('use_rimlight', False):
            add("$rimlight", "1")
            rim_exp = props.get('rimlight_exponent', 5.0)
            rim_boost = props.get('rimlight_boost', 1.0)
            add("$rimlightexponent", f"{rim_exp:.1f}")
            add("$rimlightboost", f"{rim_boost:.1f}")

    # ── Color tint ──
    if props.get('use_color2', False):
        tint = props.get('color2', (1.0, 1.0, 1.0))
        if tuple(tint) != (1.0, 1.0, 1.0):
            add("$color2",
                f"[{tint[0]:.2f} {tint[1]:.2f} {tint[2]:.2f}]")

    # ── Transparency mode ──
    if alpha_mode == "MASK":
        add("$alphatest", "1")
        add("$alphatestreference", "0.5")
        add("$allowalphatocoverage", "1")
    elif alpha_mode == "BLEND":
        add("$translucent", "1")

    lines.append('}')
    return '\n'.join(lines) + '\n'
