# Third-party notices

## day-trader-skill

Source: https://github.com/Jakeschincariol/day-trader-skill (read at commit 3d0f4ef).

Powerhouse's day-trading desk ports methods from this project into its own core: bar and
session conventions, opening-range rules, the stop and target methods, the size and risk
checks, and the Time Machine replay algorithm. Its fixtures are not copied into this
repository. Its broker tool is not ported: Powerhouse never places orders.

Ported so far:

- The bar and session conventions and the opening range (`core/src/powerhouse/intraday.py`).
- trader-exit: the stop and target methods, their rounding, the minimum-risk rule and the
  ATR (`core/src/powerhouse/exits.py`), mirrored for shorts.
- trader-budget: the units for one plan, the smallest of the max loss, position, max order and
  cash caps (`exits.units`). Not its order output.
- trader-risk: the max loss, daily loss, entries a day, reward:risk, cash and pdt rules, as
  rule-check gates (`core/src/powerhouse/gates.py`). Not its order checks.
- trader-entry: the orb and level setups, volume confirmation, the trigger time at the bar's
  close and the entry window with its half-day cutoff (`core/src/powerhouse/triggers.py`),
  mirrored for shorts; trader-alerts' and trader-exit's flat-by time, moved up on a half day.
  Not its data source.
- trader-timemachine: the replay pool, the seeded Monte Carlo with its stop-first rule, the fan
  bands, the histogram, the history replay, the stop-rule inference and the verdict wording
  (`core/src/powerhouse/timemachine.py`), on your own tape instead of its data source,
  mirrored for shorts and generalised to crypto's UTC days.

```text
MIT License

Copyright (c) 2026 Jake Schincariol

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Lucide and Feather

Source: https://lucide.dev (1.8.0). The app's icons (`app/src/kit/Icon.tsx`) are Lucide's paths,
only the ones used. Some Lucide icons derive from Feather, under its own licence below.

```text
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any purpose with or
without fee is hereby granted, provided that the above copyright notice and this permission
notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS
SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL
THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT,
NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE
OF THIS SOFTWARE.
```

```text
The MIT License (MIT)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy of this software
and associated documentation files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```
