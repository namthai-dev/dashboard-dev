import { HelloCard } from "../components/HelloCard";
import { useGreeting } from "../hooks/useGreeting";

export function HomePage() {
  const { greeting, error, loading } = useGreeting();

  return (
    <main className="page">
      <h1>ASIC Design Flow Dashboard</h1>
      <HelloCard greeting={greeting} error={error} loading={loading} />
    </main>
  );
}
