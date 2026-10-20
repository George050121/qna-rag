import { cn } from '../../lib/utils';

type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement>;

export function Textarea({ className, ...props }: TextareaProps) {
  return (
    <textarea
      className={cn(
        'w-full rounded-md border border-line bg-surface px-3 py-2',
        'text-primary placeholder-muted',
        'focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/30',
        className
      )}
      {...props}
    />
  );
}
