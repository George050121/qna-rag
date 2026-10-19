import { cn } from '../../lib/utils';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'outline' | 'ghost' | 'destructive';
  size?: 'sm' | 'md' | 'lg';
}

export function Button({ className, variant = 'default', size = 'md', ...props }: ButtonProps) {
  return (
    <button
      className={cn(
        'inline-flex items-center justify-center rounded-md font-medium transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas',
        'disabled:opacity-50 disabled:pointer-events-none',
        variant === 'default' && 'bg-accent text-accent-fg hover:bg-accent-hover focus-visible:ring-accent',
        variant === 'outline' && 'border border-line text-primary hover:bg-surface-muted focus-visible:ring-accent',
        variant === 'ghost' && 'text-secondary hover:bg-surface-muted hover:text-primary focus-visible:ring-accent',
        variant === 'destructive' && 'bg-danger text-danger-fg hover:bg-danger-hover focus-visible:ring-danger',
        size === 'sm' && 'px-3 py-1.5 text-sm',
        size === 'md' && 'px-4 py-2 text-base',
        size === 'lg' && 'px-6 py-3 text-lg',
        className
      )}
      {...props}
    />
  );
}
