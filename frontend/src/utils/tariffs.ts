import type { Tariff } from "../types";

export interface TariffPeriod extends Tariff {
  valid_until: string | null; // null = open-ended
  isCurrent: boolean;
}

const dayBefore = (isoDate: string): string => {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day - 1)).toISOString().slice(0, 10);
};

// Returns the periods newest first; each tariff is valid until the day before the next one starts.
export const toTariffPeriods = (tariffs: Tariff[]): TariffPeriod[] => {
  const sorted = [...tariffs].sort((a, b) => a.valid_from.localeCompare(b.valid_from));
  return sorted
    .map((tariff, i) => {
      const next = sorted[i + 1];
      return {
        ...tariff,
        valid_until: next ? dayBefore(next.valid_from) : null,
        isCurrent: !next,
      };
    })
    .reverse();
};

// Local calendar date as YYYY-MM-DD.
export const todayIso = (): string => new Date().toLocaleDateString("sv-SE");

export const formatPrice = (price: number): string =>
  new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(price);
