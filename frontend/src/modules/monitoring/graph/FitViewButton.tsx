import { useReactFlow } from '@xyflow/react';
import { Button } from '@/components/ui/button';

/** Fits the whole graph into view; the run graphs of monitoring and history share it. */
export function FitViewButton({ label }: { label: string }) {
  const { fitView } = useReactFlow();
  return (
    <Button type="button" size="sm" variant="outline" className="absolute right-2 top-2 z-10" onClick={() => void fitView({ padding: 0.2 })}>
      {label}
    </Button>
  );
}
