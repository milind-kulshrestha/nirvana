import { TrendingUp } from 'lucide-react';

export default function Discover() {
  return (
    <div className="min-h-screen bg-background">
      <main className="container mx-auto px-4 py-16">
        <div className="max-w-2xl mx-auto text-center space-y-6">
          <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-muted">
            <TrendingUp className="w-8 h-8 text-muted-foreground" />
          </div>
          <div>
            <h1 className="text-2xl font-semibold text-foreground mb-2">Discover</h1>
            <p className="text-muted-foreground">
              Market movers and earnings-calendar feeds are temporarily unavailable
              while we migrate to a new data backend.
            </p>
            <p className="text-sm text-muted-foreground mt-4">
              In the meantime, the agent can still answer market-discovery questions —
              try asking it directly.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
