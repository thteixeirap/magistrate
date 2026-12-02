/**
 * A dynamic route segment as the user typed it. Next 15 hands `useParams` the encoded segment;
 * a value that is not valid percent-encoding is returned as is instead of crashing the page.
 */
export function decodeParam(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}
