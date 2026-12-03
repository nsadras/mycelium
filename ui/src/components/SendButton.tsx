import { Send } from 'lucide-react';

export default function SendButton({ disabled }: { disabled: boolean }) {
  return (
    <button
      type="submit"
      aria-label="Send message"
      title="Send message"
      disabled={disabled}
      className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg bg-accent p-1.5 text-on-accent transition-colors hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-50 disabled:hover:bg-accent"
    >
      <Send size={18} />
    </button>
  );
}
