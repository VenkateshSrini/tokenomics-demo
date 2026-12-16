# 08 Demo playbook

1. `FAKE_LLM=true` run: show the SYNTHETIC DATA banner, ask "Research the Sony WH-1000XM5 headphones".
2. Overview tab: baseline cost/tokens. Switch `TOKENOMICS_PRESET=optimized` (or toggle flags in Controls).
3. Ask `[long]` (output cap) and `[loop]` (loop breaker) prompts to trigger the guards.
4. Feature Impact tab: per-feature evidence. A/B Benchmark: same prompts, flags off vs on.
5. With real keys, repeat; cache numbers appear only if the provider reports them.
