import { useState } from "react";
import { useConfirmation } from "../ConfirmationProvider";

/** Closes at once when nothing changed; asks first when it did. */
export function useGuardedClose(values: unknown, onClose: () => void) {
  const confirm = useConfirmation();
  const current = JSON.stringify(values);
  const [initial] = useState(current);
  return async () => {
    if (
      current !== initial &&
      !(await confirm({
        title: "Discard changes?",
        message: "These changes have not been saved. Closing will discard them.",
        confirmLabel: "Discard changes",
      }))
    ) {
      return;
    }
    onClose();
  };
}
