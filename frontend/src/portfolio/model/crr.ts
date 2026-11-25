/** 美式股票/ETF 期权的 Cox-Ross-Rubinstein 二叉树。理论价不是成交价。 */

export interface OptionPriceInput {
  right: "call" | "put";
  spot: number;
  strike: number;
  rate: number;
  dividendYield: number;
  volatility: number;
  timeYears: number;
  steps?: number;
  exercise?: "american" | "european";
}

export interface OptionPrice {
  price: number;
  intrinsic: number;
  delta: number;
  gamma: number;
  thetaPerYear: number;
  vegaPerVol: number;
  method: "crr" | "intrinsic" | "zero-vol" | "degenerate";
  flags: string[];
}

const MAX_VOL = 5;
const LOG_CAP = 40;

function payoff(right: "call" | "put", spot: number, strike: number): number {
  const raw = right === "call" ? spot - strike : strike - spot;
  return raw > 0 ? raw : 0;
}

function finite(value: number, fallback = 0): number {
  return Number.isFinite(value) ? value : fallback;
}

function chooseSteps(timeYears: number, volatility: number, requested?: number): number {
  if (requested != null && Number.isFinite(requested)) {
    return Math.max(2, Math.min(800, Math.round(requested)));
  }
  const stable = Math.ceil((volatility * volatility * timeYears) / 0.09);
  const base = timeYears < 0.02 ? 80 : 120;
  return Math.max(40, Math.min(180, Math.max(base, stable)));
}

function zeroVolValue(input: OptionPriceInput, spot: number, time: number): number {
  const strike = Math.max(0, finite(input.strike));
  const rate = finite(input.rate);
  const dividend = finite(input.dividendYield);
  const intrinsicNow = payoff(input.right, spot, strike);
  let best = intrinsicNow;
  const samples = 80;
  for (let i = 1; i <= samples; i += 1) {
    const t = (time * i) / samples;
    const grown = spot * Math.exp((rate - dividend) * t);
    const exercise = Math.exp(-rate * t) * payoff(input.right, finite(grown), strike);
    if (exercise > best) best = exercise;
  }
  return finite(best, intrinsicNow);
}

function zeroVolPrice(input: OptionPriceInput): OptionPrice {
  const spot = Math.max(0, finite(input.spot));
  const strike = Math.max(0, finite(input.strike));
  const time = Math.max(0, finite(input.timeYears));
  const intrinsicNow = payoff(input.right, spot, strike);
  const best = zeroVolValue(input, spot, time);
  const eps = Math.max(0.01, spot * 1e-4);
  const up = zeroVolValue(input, spot + eps, time);
  const downSpot = Math.max(0, spot - eps);
  const down = zeroVolValue(input, downSpot, time);
  const span = spot + eps - downSpot;
  const delta = span > 0 ? (up - down) / span : 0;
  const gamma = eps > 0 ? (up - 2 * best + down) / (eps * eps) : 0;
  const dt = Math.min(time, 1 / 365);
  const later = dt > 0 ? zeroVolValue(input, spot, time - dt) : best;
  const theta = dt > 0 ? (later - best) / dt : 0;
  return {
    price: best,
    intrinsic: intrinsicNow,
    delta: finite(delta),
    gamma: finite(gamma),
    thetaPerYear: finite(theta),
    vegaPerVol: 0,
    method: "zero-vol",
    flags: [],
  };
}

interface TreeCore {
  price: number;
  delta: number;
  gamma: number;
  thetaPerYear: number;
  flags: string[];
  capped: boolean;
}

function treePrice(input: OptionPriceInput, volatility: number, steps: number): TreeCore {
  const flags: string[] = [];
  const spot = Math.max(0, finite(input.spot));
  const strike = Math.max(0, finite(input.strike));
  const rate = finite(input.rate);
  const dividend = finite(input.dividendYield);
  const time = finite(input.timeYears);
  const dt = time / steps;
  const move = volatility * Math.sqrt(dt);
  const u = Math.exp(move);
  const d = Math.exp(-move);
  const growth = Math.exp((rate - dividend) * dt);
  let probability = (growth - d) / (u - d);
  if (!Number.isFinite(probability)) {
    probability = 0.5;
    flags.push("风险中性概率无法计算，已用 0.5 代替");
  } else if (probability < 0 || probability > 1) {
    probability = Math.min(1, Math.max(0, probability));
    flags.push("风险中性概率超出 [0,1]，已限制在边界内");
  }
  const discount = Math.exp(-rate * dt);
  const values = new Array<number>(steps + 1);
  let capped = false;
  for (let downMoves = 0; downMoves <= steps; downMoves += 1) {
    const logSpot = Math.log(spot) + (steps - 2 * downMoves) * move;
    const cappedLog = Math.max(-LOG_CAP, Math.min(LOG_CAP, logSpot));
    if (cappedLog !== logSpot) capped = true;
    values[downMoves] = payoff(input.right, Math.exp(cappedLog), strike);
  }
  let vu = 0;
  let vd = 0;
  let vuu = 0;
  let vud = 0;
  let vdd = 0;
  const american = input.exercise !== "european";
  for (let step = steps - 1; step >= 0; step -= 1) {
    for (let downMoves = 0; downMoves <= step; downMoves += 1) {
      const logSpot = Math.log(spot) + (step - 2 * downMoves) * move;
      const cappedLog = Math.max(-LOG_CAP, Math.min(LOG_CAP, logSpot));
      if (cappedLog !== logSpot) capped = true;
      const nodeSpot = Math.exp(cappedLog);
      const continuation = discount * (probability * values[downMoves] + (1 - probability) * values[downMoves + 1]);
      const exercise = payoff(input.right, nodeSpot, strike);
      const next = american ? Math.max(finite(continuation, exercise), exercise) : finite(continuation, exercise);
      values[downMoves] = next;
    }
    if (step === 2) {
      vuu = values[0];
      vud = values[1];
      vdd = values[2];
    }
    if (step === 1) {
      vu = values[0];
      vd = values[1];
    }
  }
  const price = finite(values[0], payoff(input.right, spot, strike));
  const su = spot * u;
  const sd = spot * d;
  const suu = spot * u * u;
  const sdd = spot * d * d;
  const delta = su !== sd ? (vu - vd) / (su - sd) : 0;
  const deltaUp = suu !== spot ? (vuu - vud) / (suu - spot) : 0;
  const deltaDown = spot !== sdd ? (vud - vdd) / (spot - sdd) : 0;
  const gammaDen = 0.5 * (suu - sdd);
  const gamma = gammaDen !== 0 ? (deltaUp - deltaDown) / gammaDen : 0;
  const theta = dt > 0 ? (vud - price) / (2 * dt) : 0;
  if (capped) flags.push("极端价格节点已限制在有限范围");
  return {
    price,
    delta: finite(delta),
    gamma: finite(gamma),
    thetaPerYear: finite(theta),
    flags,
    capped,
  };
}

export function priceEquityOption(input: OptionPriceInput): OptionPrice {
  const spot = Number.isFinite(input.spot) ? Math.max(0, input.spot) : 0;
  const strike = Number.isFinite(input.strike) ? Math.max(0, input.strike) : 0;
  const time = Number.isFinite(input.timeYears) ? input.timeYears : 0;
  const intrinsic = payoff(input.right, spot, strike);
  if (spot <= 0 || time <= 1e-8) {
    const delta = time <= 1e-8
      ? input.right === "call"
        ? (spot > strike ? 1 : spot < strike ? 0 : 0.5)
        : (spot < strike ? -1 : spot > strike ? 0 : -0.5)
      : input.right === "put" && strike > 0
        ? -1
        : 0;
    const price = spot <= 0 && input.right === "put" ? strike : intrinsic;
    return {
      price,
      intrinsic: spot <= 0 && input.right === "put" ? strike : intrinsic,
      delta,
      gamma: 0,
      thetaPerYear: 0,
      vegaPerVol: 0,
      method: time <= 1e-8 ? "intrinsic" : "degenerate",
      flags: time <= 1e-8 && time > 0 ? ["期限极短，按到期内在价值"] : spot <= 0 ? ["标的价格为 0"] : [],
    };
  }
  const volatility = Number.isFinite(input.volatility) ? input.volatility : 0;
  if (volatility <= 0) return zeroVolPrice({ ...input, spot, strike, timeYears: time, volatility: 0 });
  const flags: string[] = [];
  let usedVol = volatility;
  if (volatility > MAX_VOL) {
    usedVol = MAX_VOL;
    flags.push("IV 超过 500%，树计算使用 500% 上限");
  }
  const steps = chooseSteps(time, usedVol, input.steps);
  const core = treePrice({ ...input, spot, strike, timeYears: time }, usedVol, steps);
  const bump = 0.01;
  const up = treePrice({ ...input, spot, strike, timeYears: time }, Math.min(MAX_VOL, usedVol + bump), steps);
  const downVol = usedVol - bump;
  const vega = downVol > 1e-4
    ? (up.price - treePrice({ ...input, spot, strike, timeYears: time }, downVol, steps).price) / (2 * bump)
    : (up.price - core.price) / bump;
  const american = input.exercise !== "european";
  const price = american ? Math.max(core.price, intrinsic) : Math.max(0, core.price);
  return {
    price: finite(price, intrinsic),
    intrinsic,
    delta: core.delta,
    gamma: core.gamma,
    thetaPerYear: core.thetaPerYear,
    vegaPerVol: finite(vega),
    method: "crr",
    flags: [...flags, ...core.flags],
  };
}

export function intrinsicValue(right: "call" | "put", spot: number, strike: number): number {
  if (!Number.isFinite(spot) || !Number.isFinite(strike)) return 0;
  return payoff(right, Math.max(0, spot), Math.max(0, strike));
}
