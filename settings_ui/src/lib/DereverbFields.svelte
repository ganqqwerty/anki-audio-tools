<script lang="ts">
  import FieldTooltipTarget from "./FieldTooltipTarget.svelte";
  import { t } from "./i18n.js";
  import { DereverbAlgorithm } from "./types.js";
  import { dereverbEngineLabel, dereverbValues, type DereverbValues } from "./dereverb-parameters.js";

  const { values, onChange, disabled = false, testPrefix = "dereverb" }: {
    values: DereverbValues;
    onChange: (values: DereverbValues) => void;
    disabled?: boolean;
    testPrefix?: string;
  } = $props();

  function update(key: keyof DereverbValues, value: number | DereverbAlgorithm): void {
    onChange(dereverbValues({ ...values, [key]: value }));
  }
</script>

<div class="dereverb-fields" data-testid={testPrefix}>
  <label>
    <span>{t("dereverb.engine")}</span>
    <FieldTooltipTarget block content={t("dereverb.engine.help")}>
      <select class="settings-select" disabled={disabled} value={values.dereverb_algorithm}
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
    <span>{t("dereverb.mix")} · {Math.round(values.dereverb_mix * 100)}%</span>
    <FieldTooltipTarget block content={t("dereverb.mix.help")}>
      <input type="range" min="0" max="100" step="5" disabled={disabled}
        aria-label={t("dereverb.mix")} data-testid={`${testPrefix}-mix`} value={values.dereverb_mix * 100}
        oninput={(event) => update("dereverb_mix", event.currentTarget.valueAsNumber / 100)} />
    </FieldTooltipTarget>
  </label>
  {#if values.dereverb_algorithm === DereverbAlgorithm.NaraWpe}
    {#each [{ key: "dereverb_taps", max: 30, min: 2 }, { key: "dereverb_delay", max: 10, min: 1 }, { key: "dereverb_iterations", max: 10, min: 1 }] as setting}
      <label>
        <span>{t(`${setting.key}.label`)}</span>
        <FieldTooltipTarget block content={t(`${setting.key}.help`)}>
          <input class="settings-input" type="number" min={setting.min} max={setting.max} step="1" disabled={disabled}
            data-testid={`${testPrefix}-${setting.key}`} value={values[setting.key as keyof DereverbValues]}
            oninput={(event) => update(setting.key as keyof DereverbValues, event.currentTarget.valueAsNumber)} />
        </FieldTooltipTarget>
      </label>
    {/each}
  {:else if values.dereverb_algorithm === DereverbAlgorithm.Cathar}
    <label>
      <span>{t("dereverb_cathar_strength.label")}</span>
      <FieldTooltipTarget block content={t("dereverb_cathar_strength.help")}>
        <input class="settings-input" type="number" min="0" max="5" step="0.1" disabled={disabled}
          data-testid={`${testPrefix}-strength`} value={values.dereverb_cathar_strength}
          oninput={(event) => update("dereverb_cathar_strength", event.currentTarget.valueAsNumber)} />
      </FieldTooltipTarget>
    </label>
  {/if}
</div>

<style>
  .dereverb-fields { display: grid; gap: .65rem; min-width: 0; }
  label { display: grid; gap: .25rem; }
  select, input { width: 100%; box-sizing: border-box; }
  .dereverb-help { margin: 0; font-size: .9em; line-height: 1.45; opacity: .85; }
</style>
