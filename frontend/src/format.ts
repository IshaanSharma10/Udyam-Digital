export function money(n: number): string {
  return `Rs ${Math.round(n).toLocaleString("en-IN")}`;
}
