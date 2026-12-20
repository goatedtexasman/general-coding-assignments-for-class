# Umamusume Training Advisor

A command-line helper for Career mode. Each turn you type what the game shows you,
and it ranks every option: the 5 trainings, Rest, Recreation, Infirmary and Race.

## Run

```
python3 uma_advisor.py          # training turn advisor (loops turn by turn)
python3 uma_advisor.py event    # pick the best event choice
```

No installs needed (standard library only). It remembers your distance, turn and
stats between runs, so you can press Enter to keep the last values.

## What to enter

- **Gains**: the numbers shown on a training, e.g. `spd 14 pow 6 skill 3`.
  Short forms work: spd/sta/pow/guts/wit/skill.
- **Failure %**: the red number on the training button.
- **Cards not orange yet**: support cards there whose bond bar isn't orange.
- **Rainbow cards**: cards giving a friendship (rainbow) training there.
- **Event mode**: one line per choice, e.g. `spd 10 energy -10 hint 1 mood 1`.

## How it decides

- Each stat point is weighted for your distance (sprint/mile/medium/long), with
  less value past a target and none past 1200.
- Bond is worth a lot in Junior year, less in Classic and almost nothing in Senior.
- Expected value includes the failure %. Above 20% the training is marked risky.
- Rest gets better as energy drops. Recreation gets better as mood falls below Good.
- A goal race or a bad status condition overrides everything else.

It's a rule-of-thumb tool, not a simulator. To fit your playstyle, change the
`TARGETS` and `BASE_WEIGHT` tables at the top of `uma_advisor.py`.
