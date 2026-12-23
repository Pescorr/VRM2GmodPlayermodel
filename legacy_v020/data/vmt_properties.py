"""VMT shader property definitions, defaults, and presets.

This module provides the canonical list of VMT properties supported by the
advanced material panel, along with preset configurations for common looks.
"""

# ---------------------------------------------------------------------------
# Shader choices available in Source Engine
# ---------------------------------------------------------------------------
SHADER_ITEMS = [
    ('VertexLitGeneric', "VertexLitGeneric", "標準モデルシェーダー（推奨）"),
    ('UnlitGeneric', "UnlitGeneric", "ライティング無効（常に明るい）"),
]

# ---------------------------------------------------------------------------
# Preset definitions: name → dict of property overrides
# ---------------------------------------------------------------------------
VMT_PRESETS: dict[str, dict] = {
    'DEFAULT': {
        'label': "デフォルト",
        'description': "標準的なPhongシェーディング",
        'properties': {
            'shader': 'VertexLitGeneric',
            'use_phong': True,
            'phong_boost': 1.5,
            'phong_exponent': 25,
            'use_halflambert': True,
            'use_envmap': False,
            'use_selfillum': False,
            'use_rimlight': False,
            'use_color2': False,
        },
    },
    'GLOSSY': {
        'label': "ツルツル",
        'description': "光沢・反射あり（プラスチック風）",
        'properties': {
            'shader': 'VertexLitGeneric',
            'use_phong': True,
            'phong_boost': 5.0,
            'phong_exponent': 100,
            'use_halflambert': True,
            'use_envmap': True,
            'envmap_tint': (0.3, 0.3, 0.3),
            'use_rimlight': True,
            'rimlight_exponent': 5.0,
            'rimlight_boost': 1.5,
            'use_selfillum': False,
            'use_color2': False,
        },
    },
    'MATTE': {
        'label': "マット",
        'description': "つや消し（布・肌向き）",
        'properties': {
            'shader': 'VertexLitGeneric',
            'use_phong': True,
            'phong_boost': 0.5,
            'phong_exponent': 5,
            'use_halflambert': True,
            'use_envmap': False,
            'use_rimlight': False,
            'use_selfillum': False,
            'use_color2': False,
        },
    },
    'EMISSIVE': {
        'label': "発光",
        'description': "自発光有効（目、エフェクト向き）",
        'properties': {
            'shader': 'VertexLitGeneric',
            'use_phong': True,
            'phong_boost': 1.5,
            'phong_exponent': 25,
            'use_halflambert': True,
            'use_selfillum': True,
            'selfillum_tint': (1.0, 1.0, 1.0),
            'use_envmap': False,
            'use_rimlight': False,
            'use_color2': False,
        },
    },
    'METAL': {
        'label': "メタル",
        'description': "金属風（強い反射＋スペキュラ）",
        'properties': {
            'shader': 'VertexLitGeneric',
            'use_phong': True,
            'phong_boost': 8.0,
            'phong_exponent': 150,
            'use_halflambert': False,
            'use_envmap': True,
            'envmap_tint': (0.6, 0.6, 0.6),
            'use_rimlight': True,
            'rimlight_exponent': 3.0,
            'rimlight_boost': 2.0,
            'use_selfillum': False,
            'use_color2': False,
        },
    },
    'UNLIT': {
        'label': "アンリット",
        'description': "ライティング無効（常に同じ明るさ）",
        'properties': {
            'shader': 'UnlitGeneric',
            'use_phong': False,
            'use_halflambert': False,
            'use_envmap': False,
            'use_selfillum': False,
            'use_rimlight': False,
            'use_color2': False,
        },
    },
}

# EnumProperty items for preset selector
VMT_PRESET_ITEMS = [
    (key, preset['label'], preset['description'])
    for key, preset in VMT_PRESETS.items()
]

# ---------------------------------------------------------------------------
# Property names that are VMT-advanced (used for save/restore across scans)
# ---------------------------------------------------------------------------
_SCALAR_PROPS = (
    'shader', 'use_phong', 'phong_boost', 'phong_exponent',
    'use_envmap', 'use_selfillum', 'use_rimlight',
    'rimlight_exponent', 'rimlight_boost',
    'use_halflambert', 'use_color2',
)
_VECTOR_PROPS = ('envmap_tint', 'selfillum_tint', 'color2')


def extract_vmt_properties(item) -> dict:
    """Extract VMT advanced properties from a MaterialItem into a plain dict.

    The dict is suitable for passing to ``generate_vmt(properties=...)``.
    If the item doesn't have the advanced properties (legacy data),
    default values are returned.
    """
    props: dict = {}
    for key in _SCALAR_PROPS:
        props[key] = getattr(item, key, None)
    for key in _VECTOR_PROPS:
        vec = getattr(item, key, None)
        if vec is not None:
            props[key] = (vec[0], vec[1], vec[2])
    return props


def apply_preset(item, preset_name: str) -> None:
    """Apply a VMT preset to a MaterialItem, setting all relevant properties."""
    preset = VMT_PRESETS.get(preset_name)
    if not preset:
        return
    for key, value in preset['properties'].items():
        if key in _VECTOR_PROPS:
            vec = getattr(item, key, None)
            if vec is not None:
                for i in range(3):
                    vec[i] = value[i]
        elif hasattr(item, key):
            setattr(item, key, value)


def save_advanced_props(items) -> dict[str, dict]:
    """Save all VMT advanced properties from material_items for restoration.

    Returns dict keyed by blender_name → property dict.
    """
    saved = {}
    for item in items:
        props = {}
        for key in _SCALAR_PROPS:
            props[key] = getattr(item, key, None)
        for key in _VECTOR_PROPS:
            vec = getattr(item, key, None)
            if vec is not None:
                props[key] = (vec[0], vec[1], vec[2])
        saved[item.blender_name] = props
    return saved


def restore_advanced_props(items, saved: dict[str, dict]) -> None:
    """Restore VMT advanced properties to material_items after a scan/clear."""
    for item in items:
        props = saved.get(item.blender_name)
        if not props:
            continue
        for key in _SCALAR_PROPS:
            val = props.get(key)
            if val is not None and hasattr(item, key):
                setattr(item, key, val)
        for key in _VECTOR_PROPS:
            val = props.get(key)
            if val is not None:
                vec = getattr(item, key, None)
                if vec is not None:
                    for i in range(3):
                        vec[i] = val[i]
