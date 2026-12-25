<script lang="ts">
  import DereverbFields from "../lib/DereverbFields.svelte";
  import type { DereverbValues } from "../lib/dereverb-parameters.js";
  import { t } from "../lib/i18n.js";
  import SplitDefaultSaveButton from "./SplitDefaultSaveButton.svelte";
  import SplitRunButtons from "./SplitRunButtons.svelte";

  const { values, onChange, targetOrd, onSaveDefault, saved, onRun, showRunButton }: {
    values: DereverbValues;
    onChange: (values: DereverbValues) => void;
    targetOrd: number;
    onSaveDefault: () => void;
    saved: boolean;
    onRun: () => void;
    showRunButton: boolean;
  } = $props();
</script>

<div class="aqe-split-popover-header aqe-split-popover-header-with-action">
  <span class="aqe-split-popover-title"><strong>{t("operation.dereverb")}</strong></span>
  <SplitDefaultSaveButton onSave={onSaveDefault} {saved} testId={`aqe-split-${targetOrd}-dereverb-save-default`} />
</div>
<p class="aqe-split-popover-description">{t("dereverb.title")}</p>
<DereverbFields {values} {onChange} compact testPrefix={`aqe-split-${targetOrd}-dereverb`} />
{#if showRunButton}
  <div class="aqe-split-popover-footer">
    <SplitRunButtons commands={["aqe:dereverb"]} slug="dereverb" {targetOrd}
      labelFor={() => t("editor.split.run")} titleFor={() => t("dereverb.title")}
      onRun={() => onRun()} />
  </div>
{/if}
