import { useCallback, useState } from "react";
import { Check, ChevronDown, ChevronUp } from "lucide-react";
import * as RadixSelect from "@radix-ui/react-select";
import { cn } from "../../utils/cn";

export interface SelectProps<Value extends string> {
  value: Value;
  onValueChange: (value: Value) => void;
  options: readonly { value: Value; label: string }[];
  label: string;
  size?: "sm" | "md";
  className?: string;
  disabled?: boolean;
}

export function Select<Value extends string>({
  value, onValueChange, options, label, size = "md", className, disabled,
}: SelectProps<Value>) {
  const [container, setContainer] = useState<HTMLElement>();
  const setTrigger = useCallback((node: HTMLButtonElement | null) => {
    const layer = node?.closest<HTMLElement>("dialog, .studio-widget-overlay, .studio");
    if (layer) setContainer(layer);
  }, []);
  return (
    <RadixSelect.Root value={value} disabled={disabled} onValueChange={(next) => {
      const option = options.find((item) => item.value === next);
      if (option) onValueChange(option.value);
    }}>
      <RadixSelect.Trigger
        ref={setTrigger}
        aria-label={label}
        className={cn("studio-field studio-select-trigger", size === "sm" && "studio-field-sm", className)}
      >
        <span className="studio-select-value"><RadixSelect.Value placeholder="Chọn…" /></span>
        <RadixSelect.Icon asChild><ChevronDown size={15} aria-hidden="true" /></RadixSelect.Icon>
      </RadixSelect.Trigger>
      <RadixSelect.Portal container={container}>
        <RadixSelect.Content className="studio-select-menu" position="popper" align="start" sideOffset={5} collisionPadding={8}>
          <RadixSelect.ScrollUpButton className="studio-select-scroll"><ChevronUp size={15} /></RadixSelect.ScrollUpButton>
          <RadixSelect.Viewport>
            {options.map((option) => (
              <RadixSelect.Item className="studio-select-option" key={option.value} value={option.value}>
                <RadixSelect.ItemText>{option.label}</RadixSelect.ItemText>
                <RadixSelect.ItemIndicator><Check size={15} aria-hidden="true" /></RadixSelect.ItemIndicator>
              </RadixSelect.Item>
            ))}
          </RadixSelect.Viewport>
          <RadixSelect.ScrollDownButton className="studio-select-scroll"><ChevronDown size={15} /></RadixSelect.ScrollDownButton>
        </RadixSelect.Content>
      </RadixSelect.Portal>
    </RadixSelect.Root>
  );
}
