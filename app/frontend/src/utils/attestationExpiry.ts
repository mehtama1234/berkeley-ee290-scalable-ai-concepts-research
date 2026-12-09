const ZONED_ISO_DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/i;

/** Match the API's timezone-aware expiry contract before making a protected write. */
export function attestationExpiryError(value: string, activeReview: boolean): string | null {
  const expiry = value.trim();
  if (!expiry) {
    return activeReview ? "Active reviews require an expiry timestamp." : null;
  }
  const timestamp = Date.parse(expiry);
  if (!ZONED_ISO_DATETIME.test(expiry) || !Number.isFinite(timestamp)) {
    return "Enter a valid ISO 8601 expiry with an explicit timezone, such as 2030-01-31T23:59:59Z.";
  }
  if (activeReview && timestamp <= Date.now()) {
    return "Active review expiry must be in the future.";
  }
  return null;
}
