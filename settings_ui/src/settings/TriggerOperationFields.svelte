<script lang="ts">
  import DereverbFields from "$lib/DereverbFields.svelte";
  import DeclickFields from "$lib/DeclickFields.svelte";
  import { dereverbValues } from "$lib/dereverb-parameters.js";
  import { declickValues } from "$lib/declick-parameters.js";
  import FieldTooltipTarget from "$lib/FieldTooltipTarget.svelte";
  import { t } from "$lib/i18n.js";
  import { AudioTriggerRuleOperation, type AudioTriggerRule, type Config } from "$lib/types.js";
  import DenoiseAlgorithmField from "./DenoiseAlgorithmField.svelte";
  import { TRIGGER_OPERATIONS, parametersForTriggerOperation } from "./trigger-settings-state.js";

  const { config, rule, onChange }: {
    config: Config;
    rule: AudioTriggerRule;
    onChange: (rule: AudioTriggerRule) => void;
  } = $props();

  function selectOperation(operation: AudioTriggerRuleOperation): void {
    onChange({ ...rule, operation, parameters: parametersForTriggerOperation(operation, config) });
  }
</script>

<FieldTooltipTarget block content={t("settings.triggers.operation.tooltip")}>
  <label class="settings-field">
    <span>{t("settings.presets.operation")}</span>
    <select
      class="settings-select"
      data-testid="trigger-operation"
      value={rule.operation ?? AudioTriggerRuleOperation.Convert}
      onchange={(event) => selectOperation(event.currentTarget.value as AudioTriggerRuleOperation)}
    >
      {#each TRIGGER_OPERATIONS as operation}
        <option value={operation}>{t(`operation.${operation}`)}</option>
      {/each}
    </select>
  </label>
</FieldTooltipTarget>

{#if rule.operation === AudioTriggerRuleOperation.Denoise}
  <DenoiseAlgorithmField
    testId="trigger-denoise"
    value={rule.parameters.denoise_algorithm ?? config.denoise_algorithm}
    onSelect={(denoise_algorithm) => onChange({ ...rule, parameters: { ...rule.parameters, denoise_algorithm } })}
  />
{:else if rule.operation === AudioTriggerRuleOperation.Dereverb}
  <DereverbFields
    values={dereverbValues({ ...dereverbValues(config), ...rule.parameters })}
    onChange={(parameters) => onChange({ ...rule, parameters })}
    testPrefix="trigger-dereverb"
  />
{:else if rule.operation === AudioTriggerRuleOperation.Declick}
  <DeclickFields
    values={declickValues({ ...declickValues(config), ...rule.parameters })}
    onChange={(parameters) => onChange({ ...rule, parameters })}
    testPrefix="trigger-declick"
  />
{/if}
