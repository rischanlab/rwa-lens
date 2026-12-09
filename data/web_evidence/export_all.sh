#!/bin/bash
# Export every measured asset's August 2026 Transfer events with the paper's own pipeline.
# Run from emerald/rwa-liquidity-main:  bash ../icbda2027/web_evidence/export_all.sh
mkdir -p paper_aug2026_check/events
for pair in BUIDL:0x7712c34205737192402172409a8f7ccef8aa2aec OUSG:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92 \
  FDIT:0x48ab4e39ac59f4e88974804b04a991b3a402717f RCOIN:0x252739487c1fa66eaeae7ced41d6358ab2a6bca9 \
  USDM:0x59d9356e565ab3a36dd77763fc0d87feaf85508c ZTLN:0x917991d52aa2fc1b5612a6aa5e4e81d580f97532 \
  USYC:0x136471a34f6ef19fe571effc1ca711fdb8e49f2b USTB:0x43415eb6ff9db7e26a15b704e7a3edce97d31c4e \
  mTBILL:0xdd629e5241cbc5919847783e6c96b2de4754e438 TBILL:0xdd50c053c096cb04a3e3362e2b622529ec5f2e8a \
  STBT:0x530824da86689c9c17cdc2871ff29b058345b44a HLSCOPE:0xda2ffa104356688e74d9340519b8c17f00d7752e \
  CGT:0xf5238462e7235c7b62811567e63dd17d12c2eaa0 CANA:0x01995a697752266d8e748738aaa3f06464b8350b \
  ATT:0x90d53b872ce6421122b41a290acdd22a5ed931bd PAXG:0x45804880de22913dafe09f4980848ece6ecbaf78; do
  sym=${pair%%:*}; addr=${pair#*:}
  echo "== $sym"
  uv run python paper_aug2026_check/export_events.py ethereum:$addr paper_aug2026_check/events/$sym.csv 2>&1 | tail -2
done
