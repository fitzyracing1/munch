# Brief: risk divisor

## Goal
risk_divisor

## Spec
From the axb-predictive-echo skill: d is always taken from the PREDICTED
echo, never the real return.

    nearest = predicted[0]["range_m"] if predicted else inf
    d = 1.0 + max(0.0, 1.0 - nearest / 2.0)   # 1.0 (safe) … 2.0 (close)

Write `risk_divisor(nearest)` implementing that equation. `nearest` may
be a float or None (treated as infinity).

## Tests
risk_divisor(None) == 1.0
risk_divisor(100.0) == 1.0
risk_divisor(2.0) == 1.0
risk_divisor(1.0) == 1.5
risk_divisor(0.0) == 2.0
