"use client";

import * as RadixDialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

export const Dialog = RadixDialog.Root;
export const DialogTrigger = RadixDialog.Trigger;
export const DialogClose = RadixDialog.Close;
export const DialogPortal = RadixDialog.Portal;

interface DialogContentProps extends React.PropsWithChildren {
  title: string;
  description?: string;
  className?: string;
  hideCloseButton?: boolean;
}

export function DialogContent({
  children,
  title,
  description,
  className,
  hideCloseButton = false,
}: DialogContentProps) {
  return (
    <RadixDialog.Portal>
      {/* Overlay */}
      <RadixDialog.Overlay className="fixed inset-0 z-50 bg-black/50 data-[state=open]:animate-fade-in" />
      {/* Panel */}
      <RadixDialog.Content
        className={cn(
          "fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2",
          "rounded-modal bg-bg-panel p-6 shadow-xl",
          "data-[state=open]:animate-slide-up",
          "focus:outline-none",
          className,
        )}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <RadixDialog.Title className="text-xl font-semibold text-text-primary">
              {title}
            </RadixDialog.Title>
            {description && (
              <RadixDialog.Description className="mt-1 text-sm text-text-secondary">
                {description}
              </RadixDialog.Description>
            )}
          </div>
          {!hideCloseButton && (
            <RadixDialog.Close
              aria-label="Close dialog"
              className="rounded p-1 text-text-secondary hover:text-text-primary focus-visible:ring-2 focus-visible:ring-primary"
            >
              <X className="h-5 w-5" />
            </RadixDialog.Close>
          )}
        </div>
        <div className="mt-4">{children}</div>
      </RadixDialog.Content>
    </RadixDialog.Portal>
  );
}

/** Pre-composed confirmation dialog for destructive actions. */
interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  dangerous?: boolean;
  onConfirm: () => void;
  isLoading?: boolean;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  dangerous = false,
  onConfirm,
  isLoading = false,
}: ConfirmDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={title} description={description}>
        <div className="mt-2 flex justify-end gap-3">
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            disabled={isLoading}
            className="rounded-panel px-4 py-2 text-sm font-medium text-text-secondary hover:bg-bg-app disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isLoading}
            className={cn(
              "rounded-panel px-4 py-2 text-sm font-medium text-text-on-primary disabled:opacity-50",
              dangerous
                ? "bg-danger hover:bg-danger/90"
                : "bg-primary hover:bg-primary-hover",
            )}
          >
            {isLoading ? "…" : confirmLabel}
          </button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
