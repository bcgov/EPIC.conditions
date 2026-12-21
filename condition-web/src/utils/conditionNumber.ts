/**
 * Helpers for condition numbers. A condition number is an identifier made of
 * letters and digits only, for example "7", "7A" or "A7". It is kept exactly as
 * written in the source document; "A7" and "a7" refer to the same condition.
 */

export const CONDITION_NUMBER_ERROR = "Use only letters and numbers, for example 7 or A7.";

export const CONDITION_NUMBER_MAX_LENGTH = 50;

const CONDITION_NUMBER_PATTERN = /^[A-Za-z0-9]+$/;

/** Turns any stored or typed value into a trimmed string ("" when empty). */
export const normalizeConditionNumber = (value: unknown): string =>
  String(value ?? "").trim();

/** True when the (trimmed) value is made of letters and digits only. */
export const isValidConditionNumber = (value: unknown): boolean => {
  const normalized = normalizeConditionNumber(value);
  return (
    normalized.length <= CONDITION_NUMBER_MAX_LENGTH &&
    CONDITION_NUMBER_PATTERN.test(normalized)
  );
};

const tokenize = (value: string): string[] => value.match(/\d+|\D+/g) ?? [];

const isDigits = (token: string) => /^\d/.test(token);

const compareDigitTokens = (a: string, b: string): number => {
  // Compare numerically without Number() so long digit runs stay exact.
  const left = a.replace(/^0+(?=\d)/, "");
  const right = b.replace(/^0+(?=\d)/, "");
  if (left.length !== right.length) return left.length - right.length;
  if (left !== right) return left < right ? -1 : 1;
  return 0;
};

/**
 * Natural order for condition numbers: 1, 2, 7, 7A, 10, A1, A2, A10, B1.
 * Digit runs compare numerically and sort before letters, letters compare
 * case-insensitively, a shorter prefix sorts first, and empty values sort last.
 */
export const compareConditionNumbers = (a: unknown, b: unknown): number => {
  const left = normalizeConditionNumber(a);
  const right = normalizeConditionNumber(b);

  if (!left || !right) {
    if (left === right) return 0;
    return left ? -1 : 1;
  }

  const leftTokens = tokenize(left);
  const rightTokens = tokenize(right);
  const length = Math.min(leftTokens.length, rightTokens.length);

  for (let i = 0; i < length; i++) {
    const leftToken = leftTokens[i];
    const rightToken = rightTokens[i];
    const leftIsDigits = isDigits(leftToken);
    const rightIsDigits = isDigits(rightToken);

    if (leftIsDigits !== rightIsDigits) return leftIsDigits ? -1 : 1;

    if (leftIsDigits) {
      const result = compareDigitTokens(leftToken, rightToken);
      if (result !== 0) return result;
    } else {
      const leftLower = leftToken.toLowerCase();
      const rightLower = rightToken.toLowerCase();
      if (leftLower !== rightLower) return leftLower < rightLower ? -1 : 1;
    }
  }

  if (leftTokens.length !== rightTokens.length) {
    return leftTokens.length - rightTokens.length;
  }

  // Same number ("A7" vs "a7", "7" vs "07"): fall back to the raw text so the order is stable.
  if (left === right) return 0;
  return left < right ? -1 : 1;
};

/**
 * True when an API error is the server rejecting the condition number format
 * (400 with the format message anywhere in the response body).
 */
export const isConditionNumberFormatError = (error: unknown): boolean => {
  const response = (error as { response?: { status?: number; data?: unknown } })?.response;
  if (response?.status !== 400) return false;
  try {
    return JSON.stringify(response.data ?? "").includes(CONDITION_NUMBER_ERROR);
  } catch {
    return false;
  }
};
