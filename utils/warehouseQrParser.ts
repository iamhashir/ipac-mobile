export const parseScannedItemNumber = (rawCode: string): string | null => {
  const normalized = String(rawCode || '').trim();
  if (!normalized) return null;

  const firstSegment = normalized.split('-')[0]?.trim() || '';
  const cleaned = firstSegment.replace(/\s+/g, '');
  return cleaned || null;
};

export const parseScannedDefaultBin = (rawCode: string): string | null => {
  const normalized = String(rawCode || '').trim();
  if (!normalized) return null;

  const segments = normalized.split('-');
  if (segments.length < 2) return null;

  const fallbackSegment = segments.slice(1).join('-').trim();
  const cleaned = fallbackSegment.replace(/\s+/g, '');
  return cleaned || null;
};

