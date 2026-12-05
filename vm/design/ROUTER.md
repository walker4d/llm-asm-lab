# Question-type router

Written Dec 5, 2026. The patch is stored in this folder and is **not applied** to `upstream/`.

## Default

Once `router_flag.patch` is applied (after `bio_flags.patch`), the router is **on by default**. Pass `router=0` on the mini OS command line to disable it. The five biological flags (`sparse`, `sentinel`, `reflex`, `signal`, `sleep`) stay off by default. This patch does not include naive layer looping.

The Dec 4–5 quality pilots used an earlier opt-in binary (`bio_router` defaulted to 0, enabled with `router=1`). Locking it in is only this default change. The classify-and-budget code is the same.

## Apply

```
# start from a copy of upstream/ (commit 31ec3af), not the in-repo tree
git apply vm/design/bio_flags.patch
git apply vm/design/router_flag.patch
make BUILD=build-sse2 SSE2=1 os
```

The patch changes:

- `02-baremetal-os/bio_router.inc` (new): keyword classifier, think/budget policy, `bio_router` default 1
- `02-baremetal-os/bio_os.inc`: parse `router=0|1`
- `02-baremetal-os/kernel.asm`: call `bio_router_apply` after the command line is parsed, before tokenization
- `02-baremetal-os/os_constants.inc`: `RT_MAXQ`
- `Makefile`: object files also depend on `bio_router.inc`

## What it does

1. Classifies the question before tokenization, using keywords on the text after the last `Q: `. Types: factual, math, yesno, open, chitchat, code.
2. Forces `think=0` for factual, yesno and chitchat. Math, open and code keep the caller's `think=` setting.
3. Sets `max_tokens` to `min(max_tokens, budget)`. Budgets: factual 8, math 12, yesno 4, open 96, chitchat 32, code 128.
4. Routing to "relevant parts" is a no-op on dense Qwen3-0.6B.

Serial line: `[bio] router type=<name> budget=<n> think=<0|1> route=noop-dense`. The router does not set `bio_any`.

## Dec 5 TCG pilot (VALID for quality and wall time)

See `vm/results/2026-12-05/router/`. Control 23/30, 7.5% hallucination, 16 tokens, median 87.4 s. Router 23/30, 7.5%, 8.7 tokens, median 76.9 s. Router plus all bio flags 21/30, 2.5% hallucination, 9/30 false refusals. TCG speeds are not comparable to earlier KVM numbers.

## Smoke test of the default-on kernel (Dec 5, 2026, 12:36 PM Jamaica time)

A fresh copy of `upstream/` with both patches applied was built with `make BUILD=... SSE2=1 os` and booted under QEMU TCG (`-cpu Nehalem -m 1G -smp 2`) on the France-capital pilot question, with no `router=` key on the command line. The serial log printed `[bio] router type=factual budget=8 think=0 route=noop-dense`, generated 8 tokens starting with "Paris", and reported a 113 MiB guest arena. Wall time was about 81 s. The `router=0` path was not re-smoked in that check.
