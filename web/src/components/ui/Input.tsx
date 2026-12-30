import React from "react";
import { cn } from "../../utils/cn";

export interface InputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "size"> {
  size?: "sm" | "md";
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, size = "md", ...props }, ref) => (
    <input {...props} ref={ref} className={cn("studio-field", size === "sm" && "studio-field-sm", className)} />
  )
);

Input.displayName = "Input";

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => (
    <textarea {...props} ref={ref} className={cn("studio-field studio-textarea", className)} />
  )
);

Textarea.displayName = "Textarea";
