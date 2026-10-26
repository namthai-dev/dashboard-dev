import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";

export function ProjectsPage() {
  return (
    <>
      <PageHeader
        title="Projects"
        description="Follow every design flow from RTL to tapeout."
      />
      <LoadingState label="Loading projects…" />
    </>
  );
}
