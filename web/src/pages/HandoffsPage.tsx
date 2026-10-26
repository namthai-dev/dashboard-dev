import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";

export function HandoffsPage() {
  return (
    <>
      <PageHeader
        title="Handoffs"
        description="Review deliverables sent between design stages."
      />
      <LoadingState label="Loading handoffs…" />
    </>
  );
}
