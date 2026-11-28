"""Keep de-reverb engines independent of Anki and UI lifecycle code."""
from .contract_schema import Layer, SideEffect, contract

DEREVERB_CONTRACTS = {
    "audio_dereverb_settings": contract("audio_dereverb_settings", layer=Layer.IMPORT_SAFE_CORE),
    "audio_dereverb_pcm": contract("audio_dereverb_pcm", layer=Layer.IMPORT_SAFE_CORE),
    "audio_dereverb_dsp": contract(
        "audio_dereverb_dsp", layer=Layer.IMPORT_SAFE_CORE,
    ),
    "audio_dereverb_engines": contract(
        "audio_dereverb_engines", layer=Layer.IMPORT_SAFE_CORE,
        allowed_addon_deps=("audio_dereverb_dsp", "audio_dereverb_pcm", "audio_dereverb_settings",
                            "audio_external", "errors", "runtime_platform"),
    ),
    "audio_dereverb": contract(
        "audio_dereverb", layer=Layer.IMPORT_SAFE_CORE,
        allowed_addon_deps=("audio_commands", "audio_dereverb_engines", "audio_external",
                            "audio_output_policy", "audio_state", "audio_tools", "audio_types", "errors"),
        allowed_side_effects=(SideEffect.TEMP_FILESYSTEM_CLEANUP,),
    ),
}
