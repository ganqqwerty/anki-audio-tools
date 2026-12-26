<script lang="ts">
  import { DENOISE_ALGORITHM_VALUES, isDenoiseAlgorithm } from "$lib/audio-operation-parameters.js";
  import { choiceTooltip, denoiseAlgorithmTooltip } from "$lib/audio-option-tooltips.js";
  import { t } from "$lib/i18n.js";
  import type { DenoiseAlgorithm } from "$lib/types.js";
  import SettingsChoiceGroup from "./SettingsChoiceGroup.svelte";

  const {
    label = t("settings.denoise_algorithm.method"),
    testId,
    value,
    onSelect,
  }: {
    label?: string;
    testId: string;
    value: DenoiseAlgorithm;
    onSelect: (value: DenoiseAlgorithm) => void;
  } = $props();
</script>

<label class="settings-field">
  <span>{label}</span>
  <SettingsChoiceGroup
    ariaLabel={label}
    options={DENOISE_ALGORITHM_VALUES.map((algorithm) => ({
      label: t(`settings.denoise_algorithm.${algorithm}`),
      tooltip: choiceTooltip(t(`settings.denoise_algorithm.${algorithm}`), denoiseAlgorithmTooltip(algorithm)),
      value: algorithm,
    }))}
    {testId}
    {value}
    onSelect={(selected) => {
      if (typeof selected === "string" && isDenoiseAlgorithm(selected)) onSelect(selected);
    }}
  />
</label>
