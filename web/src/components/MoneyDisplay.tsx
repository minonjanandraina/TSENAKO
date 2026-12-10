import { formatAriary } from "@/lib/money";

export function MoneyDisplay({ amount }: { amount: number }) {
  return <span className="money">{formatAriary(amount)}</span>;
}
