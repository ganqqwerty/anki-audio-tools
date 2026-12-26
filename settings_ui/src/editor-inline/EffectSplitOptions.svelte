<script module lang="ts">
  import type { DeclickValues } from "../lib/declick-parameters.js";
  import type { DereverbValues } from "../lib/dereverb-parameters.js";

  export interface EffectOptions {
    declick: DeclickValues;
    applyDeclick: (values: DeclickValues) => void;
    dereverb: DereverbValues;
    applyDereverb: (values: DereverbValues) => void;
  }
</script>

<script lang="ts">
  import DeclickFields from "../lib/DeclickFields.svelte";
  import DereverbFields from "../lib/DereverbFields.svelte";
  import type { ButtonSpec } from "./types.js";
  import { t } from "../lib/i18n.js";
  import SplitDefaultSaveButton from "./SplitDefaultSaveButton.svelte";
  import SplitRunButtons from "./SplitRunButtons.svelte";

  const { button, effects, slug, targetOrd, onSaveDefault, saved, onRun, showRunButton }: {
    button: ButtonSpec;
    effects: EffectOptions;
    slug: string;
    targetOrd: number;
    onSaveDefault: () => void;
    saved: boolean;
    onRun: () => void;
    showRunButton: boolean;
  } = $props();
</script>

<div class="aqe-split-popover-header aqe-split-popover-header-with-action">
  <span class="aqe-split-popover-title"><strong>{button.label}</strong></span>
  <SplitDefaultSaveButton onSave={onSaveDefault} {saved} testId={`aqe-split-${targetOrd}-${slug}-save-default`} />
</div>
<p class="aqe-split-popover-description">{button.title}</p>
{#if button.command === "aqe:declick"}
  <DeclickFields values={effects.declick} onChange={effects.applyDeclick} compact testPrefix={`aqe-split-${targetOrd}-${slug}`} />
{:else}
  <DereverbFields values={effects.dereverb} onChange={effects.applyDereverb} compact testPrefix={`aqe-split-${targetOrd}-${slug}`} />
{/if}
{#if showRunButton}
  <div class="aqe-split-popover-footer">
    <SplitRunButtons commands={[button.command]} {slug} {targetOrd}
      labelFor={() => t("editor.split.run")} titleFor={() => button.title}
      onRun={() => onRun()} />
  </div>
{/if}
