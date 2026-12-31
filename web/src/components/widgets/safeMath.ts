const ALLOWED_MATH = new Set([
  "sin", "cos", "tan", "asin", "acos", "atan",
  "sqrt", "abs", "exp", "log", "log10",
  "pow", "min", "max", "floor", "ceil", "round",
]);
const ALLOWED_CONST = new Set(["pi", "e", "PI", "E"]);
const SAFE_KEY = /^[A-Za-z_][A-Za-z0-9_]*$/;

export function compileMathExpression(
  raw: string,
  varKeys: string[]
): ((vars: Record<string, number>) => number | null) | null {
  const trimmed = (raw || "").trim();
  if (!trimmed || trimmed.length > 240) return null;
  if (!/^[A-Za-z0-9_+\-*/^().,\s]+$/.test(trimmed)) return null;

  const allowedVars = new Set(varKeys.filter((k) => SAFE_KEY.test(k)));
  const identifiers = trimmed.match(/[A-Za-z_][A-Za-z0-9_]*/g) || [];
  for (const id of identifiers) {
    if (!allowedVars.has(id) && !ALLOWED_MATH.has(id) && !ALLOWED_CONST.has(id)) {
      return null;
    }
  }

  const expr = trimmed.replace(/\^/g, "**");
  try {
    const scopeKeys = Array.from(allowedVars);
    const fn = new Function(
      "Math",
      "pi",
      "e",
      "PI",
      "E",
      ...ALLOWED_MATH,
      ...scopeKeys,
      `"use strict"; return (${expr});`
    );
    const mathArgs = Array.from(ALLOWED_MATH).map((name) => (Math as unknown as Record<string, unknown>)[name]);
    return (vars: Record<string, number>) => {
      try {
        const val = fn(
          Math,
          Math.PI,
          Math.E,
          Math.PI,
          Math.E,
          ...mathArgs,
          ...scopeKeys.map((k) => vars[k] ?? 0)
        );
        return typeof val === "number" && Number.isFinite(val) ? val : null;
      } catch {
        return null;
      }
    };
  } catch {
    return null;
  }
}
