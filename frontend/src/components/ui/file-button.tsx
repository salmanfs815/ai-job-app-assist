import type { ReactNode, RefObject } from "react";

import { Button, type ButtonProps } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Picks a PDF or DOCX. A native file input does the work; its label looks like a button. */
export function FileButton({
  id,
  inputRef,
  disabled,
  onFile,
  className,
  children,
  ...button
}: Pick<ButtonProps, "variant" | "size" | "className"> & {
  id: string;
  inputRef: RefObject<HTMLInputElement | null>;
  disabled: boolean;
  onFile: (file: File | null) => void;
  children: ReactNode;
}) {
  return (
    <span className="relative flex">
      <input
        ref={inputRef}
        id={id}
        type="file"
        accept=".pdf,.docx"
        className="peer sr-only"
        disabled={disabled}
        onChange={(event) => onFile(event.target.files?.[0] ?? null)}
      />
      <Button
        asChild
        aria-disabled={disabled}
        className={cn(
          "h-auto min-h-9 flex-1 py-1.5 whitespace-normal",
          // The input is invisible, so its label shows the focus ring.
          "peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ring",
          className,
        )}
        {...button}
      >
        <label htmlFor={id}>{children}</label>
      </Button>
    </span>
  );
}
