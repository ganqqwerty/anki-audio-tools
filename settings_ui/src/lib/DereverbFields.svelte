<script lang="ts">
  import FieldTooltipTarget from "./FieldTooltipTarget.svelte";
  import UnitNumberInput from "./UnitNumberInput.svelte";
  import ValueSlider from "./ValueSlider.svelte";
  import { t } from "./i18n.js";
  import { DereverbAlgorithm } from "./types.js";
  import { dereverbEngineLabel, dereverbValues, type DereverbValues } from "./dereverb-parameters.js";

  const { values, onChange, compact = false, disabled = false, testPrefix = "dereverb" }: {
    values: DereverbValues;
    onChange: (values: DereverbValues) => void;
    compact?: boolean;
    disabled?: boolean;
    testPrefix?: string;
  } = $props();

  function update(key: keyof DereverbValues, value: number | DereverbAlgorithm): void {
    onChange(dereverbValues({ ...values, [key]: value }));
  }
</script>

<div class="dereverb-fields" class:dereverb-fields-compact={compact} data-testid={testPrefix}>
  <label>
    <span class="dereverb-label">{t("dereverb.engine")}</span>
    <FieldTooltipTarget block content={t("dereverb.engine.help")}>
      <select disabled={disabled} value={values.dereverb_algorithm}
        data-testid={`${testPrefix}-engine`}
        onchange={(event) => update("dereverb_algorithm", event.currentTarget.value as DereverbAlgorithm)}>
        {#each Object.values(DereverbAlgorithm) as engine}
          <option value={engine}>{dereverbEngineLabel(engine)}</option>
        {/each}
      </select>
    </FieldTooltipTarget>
  </label>
  <p class="dereverb-help">{t(`dereverb.engine.${values.dereverb_algorithm}.help`)}</p>
  <label>
    <span class="dereverb-label">{t("dereverb.mix")}</span>
    <FieldTooltipTarget block content={t("dereverb.mix.help")}>
      <ValueSlider min="0" max="100" step="5" {disabled}
        ariaLabel={t("dereverb.mix")} testId={`${testPrefix}-mix`} value={values.dereverb_mix * 100}
        formatValue={(value) => `${Math.round(value)}%`}
        onValueInput={(value) => update("dereverb_mix", value / 100)} />
    </FieldTooltipTarget>
  </label>
  {#if values.dereverb_algorithm === DereverbAlgorithm.NaraWpe}
    {#each [{ key: "dereverb_taps", max: 30, min: 2 }, { key: "dereverb_delay", max: 10, min: 1 }, { key: "dereverb_iterations", max: 10, min: 1 }] as setting}
      <label>
        <span class="dereverb-label">{t(`${setting.key}.label`)}</span>
        <FieldTooltipTarget block content={t(`${setting.key}.help`)}>
          <UnitNumberInput block density={compact ? "compact" : "comfortable"}
            min={setting.min} max={setting.max} step="1" {disabled}
            ariaLabel={t(`${setting.key}.label`)} testId={`${testPrefix}-${setting.key}`}
            value={Number(values[setting.key as keyof DereverbValues])}
            onValueInput={(value) => update(setting.key as keyof DereverbValues, value)} />
        </FieldTooltipTarget>
      </label>
    {/each}
  {:else if values.dereverb_algorithm === DereverbAlgorithm.Cathar}
    <label>
      <span class="dereverb-label">{t("dereverb_cathar_strength.label")}</span>
      <FieldTooltipTarget block content={t("dereverb_cathar_strength.help")}>
        <UnitNumberInput block density={compact ? "compact" : "comfortable"}
          min="0" max="5" step="0.1" {disabled}
          ariaLabel={t("dereverb_cathar_strength.label")} testId={`${testPrefix}-strength`}
          value={values.dereverb_cathar_strength}
          onValueInput={(value) => update("dereverb_cathar_strength", value)} />
      </FieldTooltipTarget>
    </label>
  {/if}
</div>

<style>
  .dereverb-fields {
    display: grid;
    gap: 10px;
    min-width: 0;
  }

  .dereverb-fields label {
    display: grid;
    gap: 6px;
    min-width: 0;
  }

  .dereverb-fields .dereverb-label {
    color: var(--fg-subtle, currentColor);
    font-size: 0.85rem;
    font-weight: 600;
  }

  .dereverb-fields select {
    background: var(--canvas-elevated, Field);
    border: 1px solid var(--border, ButtonBorder);
    border-radius: 6px;
    box-sizing: border-box;
    color: var(--fg, FieldText);
    font: inherit;
    min-height: 34px;
    min-width: 0;
    padding: 6px 8px;
    width: 100%;
  }

  .dereverb-fields .dereverb-help {
    color: var(--aqe-text-muted-color, var(--fg-subtle, currentColor));
    font-size: 0.75rem;
    line-height: 1.4;
    margin: 0;
  }

  .dereverb-fields-compact {
    gap: 8px;
  }

  .dereverb-fields-compact label {
    gap: 4px;
  }

  .dereverb-fields-compact .dereverb-label,
  .dereverb-fields-compact .dereverb-help {
    font-size: 11px;
  }

  .dereverb-fields-compact select {
    border-radius: 5px;
    font-size: 11px;
    min-height: 24px;
    padding: 2px 4px;
  }
</style>
