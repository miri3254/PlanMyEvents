/** What to show when a request fails: the server's own Hebrew text, or `fallback`.
 *  Never the browser's technical message ("Http failure response for…"). */
export function apiErrorMessage(error: any, fallback: string): string {
  const detail = error?.error?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (error?.status === 0) return 'התוכנה לא מגיבה. יש לסגור אותה, לפתוח שוב ולנסות שוב.';
  return fallback;
}
