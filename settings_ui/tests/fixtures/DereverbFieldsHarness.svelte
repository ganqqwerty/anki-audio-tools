<script lang="ts">
  import AqeTooltipProvider from "../../src/lib/AqeTooltipProvider.svelte";
  import DereverbFields from "../../src/lib/DereverbFields.svelte";
  import type { DereverbValues } from "../../src/lib/dereverb-parameters.js";
  const { values, onChange, testPrefix }: { values: DereverbValues; onChange: (values: DereverbValues) => void; testPrefix: string } = $props();
</script>
<AqeTooltipProvider><DereverbFields {values} {onChange} {testPrefix} /></AqeTooltipProvider>
