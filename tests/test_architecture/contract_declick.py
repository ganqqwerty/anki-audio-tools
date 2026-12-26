"""Keep mouth click repair independent of Anki and plug-in hosting isolated."""

from .contract_schema import Layer, SideEffect, contract

DECLICK_CONTRACTS = {
    "audio_declick_settings": contract(
        "audio_declick_settings", layer=Layer.IMPORT_SAFE_CORE,
        allowed_addon_deps=("audio_dereverb_settings",),
    ),
    "audio_declick_filters": contract("audio_declick_filters", layer=Layer.IMPORT_SAFE_CORE),
    "audio_declick_spectral": contract(
        "audio_declick_spectral", layer=Layer.IMPORT_SAFE_CORE,
        allowed_addon_deps=("audio_declick_settings",),
    ),
    "audio_declick_dsp": contract(
        "audio_declick_dsp", layer=Layer.IMPORT_SAFE_CORE,
        allowed_addon_deps=("audio_declick_filters", "audio_declick_settings", "audio_declick_spectral"),
    ),
    "audio_declick_rx": contract("audio_declick_rx", layer=Layer.IMPORT_SAFE_CORE),
    "audio_declick": contract(
        "audio_declick", layer=Layer.IMPORT_SAFE_CORE,
        allowed_addon_deps=(
            "audio_commands", "audio_declick_dsp", "audio_declick_settings", "audio_external",
            "audio_output_policy", "audio_state", "audio_tools", "audio_types", "errors", "i18n", "vendor_runtime",
        ),
        allowed_side_effects=(SideEffect.TEMP_FILESYSTEM_CLEANUP,),
    ),
}
