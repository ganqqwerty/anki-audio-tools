<script lang="ts">
  import { t } from "$lib/i18n.js";
  import { formatOutputFormat } from "$lib/audio-operation-parameters.js";
  import type { BatchInitialState } from "$lib/types.js";
  import type { BatchFormState } from "./batch-state.js";
  import { setAudioExportFieldSelected } from "./export-state.js";

  interface Props {
    state: BatchInitialState;
    form: BatchFormState;
    disabled: boolean;
  }

  let { state, form = $bindable(), disabled }: Props = $props();
  const groups = $derived(state.normalization_fields ?? []);

  function selectAll(checked: boolean): void {
    form.selectedFields = Object.fromEntries(
      groups.map(group => [group.notetype_name, new Set(checked ? group.fields : [])]),
    );
  }
</script>

<section>
  {#if groups.length === 0}
    <p>{t("batch.normalize.empty")}</p>
  {:else}
    <p>{t("batch.normalize.help")}</p>
    <div class="actions">
      <button type="button" {disabled} onclick={() => selectAll(true)}>{t("batch.normalize.all")}</button>
      <button type="button" {disabled} onclick={() => selectAll(false)}>{t("batch.normalize.clear")}</button>
      <span>−16 LUFS · {formatOutputFormat(state.defaults.output_format)}</span>
    </div>
    <div class="fields">
      {#each groups as group}
        <fieldset>
          <legend>{group.notetype_name}</legend>
          {#each group.fields as field}
            <label>
              <input type="checkbox" data-testid="normalize-field" value={field} {disabled}
                checked={form.selectedFields[group.notetype_name]?.has(field) ?? false}
                onchange={(event) => setAudioExportFieldSelected(form, group.notetype_name, field, event.currentTarget.checked)}
              />
              {field}
            </label>
          {/each}
        </fieldset>
      {/each}
    </div>
  {/if}
</section>

<style>
  section { grid-column: 1 / -1; font-size: 12px; }
  p { margin: 0 0 8px; line-height: 1.4; }
  .actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .actions span { margin-inline-start: auto; }
  .fields { max-height: 155px; overflow: auto; margin-top: 8px; }
  fieldset { border: 1px solid var(--border, ButtonBorder); border-radius: 6px; margin: 0 0 6px; }
  legend { font-weight: 600; }
  label { display: inline-flex; align-items: center; gap: 4px; margin-inline-end: 14px; min-height: 26px; }
</style>
