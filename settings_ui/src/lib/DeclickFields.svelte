<script lang="ts">
  import FieldTooltipTarget from "./FieldTooltipTarget.svelte";
  import ValueSlider from "./ValueSlider.svelte";
  import { DECLICK_ENGINES, SPEECH_PRESETS, declickEngineLabel, declickValues, type DeclickValues } from "./declick-parameters.js";
  import { t } from "./i18n.js";
  import { DeclickAlgorithm } from "./types.js";

  const { values, onChange, testPrefix, compact = false, disabled = false }: {
    values: DeclickValues;
    onChange: (values: DeclickValues) => void;
    testPrefix: string;
    compact?: boolean;
    disabled?: boolean;
  } = $props();

  const controls = ["sensitivity", "strength", "max_click_ms"] as const;

  function update(patch: Partial<DeclickValues>): void {
    onChange(declickValues({ ...values, ...patch }));
  }

  function matches(preset: DeclickValues): boolean {
    return preset.declick_sensitivity === values.declick_sensitivity
      && preset.declick_strength === values.declick_strength
      && preset.declick_max_click_ms === values.declick_max_click_ms;
  }
</script>

<div class="declick-fields" class:compact data-testid={testPrefix}>
  <label>
    <span>{t("declick.engine")}</span>
    <FieldTooltipTarget block content={t("declick.engine.help")}>
      <select {disabled} value={values.declick_algorithm} data-testid={`${testPrefix}-engine`}
        onchange={(event) => update({ declick_algorithm: event.currentTarget.value as DeclickAlgorithm })}>
        {#each DECLICK_ENGINES as engine}
          <option value={engine}>{declickEngineLabel(engine)}</option>
        {/each}
      </select>
    </FieldTooltipTarget>
  </label>
  <p>{t(`declick.engine.${values.declick_algorithm}.help`)}</p>
  {#if values.declick_algorithm === DeclickAlgorithm.Speech}
    <div class="presets" role="group" aria-label={t("declick.preset")}>
      {#each Object.entries(SPEECH_PRESETS) as [name, preset]}
        <button type="button" {disabled} aria-pressed={matches(preset)}
          data-testid={`${testPrefix}-preset-${name}`} onclick={() => update(preset)}>
          {t(`declick.preset.${name}`)}
        </button>
      {/each}
    </div>
  {/if}
  {#each controls as control}
    {@const duration = control === "max_click_ms"}
    {#if !duration || values.declick_algorithm !== DeclickAlgorithm.Izotope}
      <label class="tuning">
        <span>{t(`declick.${control}`)}</span>
        <FieldTooltipTarget block content={t(`declick.${control}.help`)}>
          <ValueSlider {disabled} min={duration ? 0.1 : 0} max={duration ? 5 : 100} step={duration ? 0.1 : 1}
            ariaLabel={t(`declick.${control}`)} testId={`${testPrefix}-${duration ? "max-click-ms" : control}`}
            value={values[`declick_${control}`]} formatValue={(value) => duration ? `${value} ms` : `${value}%`}
            onValueInput={(value) => update({ [`declick_${control}`]: value })} />
        </FieldTooltipTarget>
      </label>
    {/if}
  {/each}
</div>

<style>
  .declick-fields, .declick-fields label {
    display: grid;
    gap: 6px;
    min-width: 0;
  }

  .declick-fields {
    gap: 10px;
  }

  .declick-fields label > span, .declick-fields p {
    color: var(--aqe-text-muted-color, var(--fg-subtle, currentColor));
    font-size: 0.85rem;
    line-height: 1.4;
    margin: 0;
  }

  .declick-fields label > span {
    font-weight: 600;
  }

  .declick-fields select, .declick-fields button {
    background: var(--canvas-elevated, Field);
    border: 1px solid var(--border, ButtonBorder);
    border-radius: 6px;
    box-sizing: border-box;
    color: var(--fg, FieldText);
    font: inherit;
    min-height: 32px;
    min-width: 0;
    padding: 5px 8px;
  }

  .declick-fields select {
    width: 100%;
  }

  .presets {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .presets button {
    flex: 1;
    white-space: normal;
  }

  .presets button[aria-pressed="true"] {
    border-color: var(--aqe-accent-border-color, Highlight);
    box-shadow: inset 0 0 0 1px var(--aqe-accent-border-color, Highlight);
    font-weight: 600;
  }

  .declick-fields.compact {
    gap: 6px;
  }

  .compact .tuning {
    align-items: center;
    grid-template-columns: 36% minmax(0, 1fr);
    padding-inline-end: 12px;
  }

  .compact label > span, .compact p, .compact button, .compact select {
    font-size: 11px;
  }

  .compact button, .compact select {
    min-height: 24px;
    padding: 3px 5px;
  }
</style>
