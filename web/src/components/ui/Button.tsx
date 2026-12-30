import React from "react";
import { cn } from "../../utils/cn";

export type ButtonVariant = "default" | "primary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "icon";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

const variants: Record<ButtonVariant, string> = {
  default: "",
  primary: "studio-primary",
  ghost: "studio-ghost",
  danger: "studio-danger",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "md", type = "button", ...props }, ref) => (
    <button
      {...props}
      ref={ref}
      type={type}
      className={cn(size === "icon" ? "studio-icon" : "studio-button", variants[variant], size === "sm" && "studio-button-sm", className)}
    />
  )
);

Button.displayName = "Button";
