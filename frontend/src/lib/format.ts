export const CURRENCY_SYMBOLS: Record<string, string> = {
  INR: "₹",
  USD: "$",
  EUR: "€",
  GBP: "£",
};

export function formatCurrency(
  amount: number | null | undefined,
  currencyCode?: string | null,
): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) {
    return "—";
  }
  const cleanCurrency = (currencyCode || "").toUpperCase().trim();
  const symbol = CURRENCY_SYMBOLS[cleanCurrency];

  if (cleanCurrency === "INR") {
    // Format according to Indian numbering system (e.g. ₹1,499.50)
    const formatted = new Intl.NumberFormat("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
    return `₹${formatted}`;
  }

  if (cleanCurrency === "USD" || cleanCurrency === "EUR" || cleanCurrency === "GBP") {
    return new Intl.NumberFormat(
      cleanCurrency === "EUR" ? "de-DE" : cleanCurrency === "GBP" ? "en-GB" : "en-US",
      {
        style: "currency",
        currency: cleanCurrency,
      },
    ).format(amount);
  }

  // If currency is known symbol
  if (symbol) {
    return `${symbol}${amount.toFixed(2)}`;
  }

  // If no currency detected, show plain number without fabricating a dollar sign
  return amount.toFixed(2);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? new Date(`${value}T00:00:00`)
    : new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
