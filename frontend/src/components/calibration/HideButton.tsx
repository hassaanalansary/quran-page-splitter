import { X } from "lucide-react";

import { cn } from "@/lib/utils";

/** The × that puts a part of the step away. What it hides comes back by a button that
 * takes its place elsewhere, so nothing is lost by pressing it. */
export function HideButton({
  label,
  onHide,
  className,
}: {
  label: string;
  onHide: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={onHide}
      className={cn(
        "flex h-6 w-6 flex-none cursor-pointer items-center justify-center rounded-[6px] text-ink-3 transition-colors hover:bg-sunk hover:text-ink",
        className,
      )}
    >
      <X size={14} aria-hidden="true" />
    </button>
  );
}
