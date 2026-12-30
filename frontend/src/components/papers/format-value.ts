/** A result's value as text. */
const SUPERSCRIPT: Record<string, string> = { '-': '⁻', '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹' };

/** `28.4`, `4.92 %`, `2.3 × 10¹⁹ FLOPs`: at most four significant digits. */
export function formatValue(value: number, unit: string | null): string {
  const magnitude = Math.abs(value);
  let text: string;
  if (magnitude !== 0 && (magnitude >= 1e6 || magnitude < 1e-3)) {
    const [mantissa = '', exponent = ''] = value.toExponential(2).split('e');
    const digits = exponent.replace('+', '').replace(/./g, (c) => SUPERSCRIPT[c] ?? c);
    text = `${String(Number(mantissa))} × 10${digits}`;
  } else {
    text = value.toLocaleString('en-GB', { maximumSignificantDigits: 4 });
  }
  return unit ? `${text} ${unit}` : text;
}
