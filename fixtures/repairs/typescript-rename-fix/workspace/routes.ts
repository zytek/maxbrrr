import { formatId } from "./keys.ts";

export function path(value: string): string {
  return "/v1/items/" + encodeURIComponent(formatId(value));
}

export function audit(value: string): string {
  return "formatId:" + formatId(value);
}
