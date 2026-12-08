import { DeliveryDraftEditor } from "../../../../components/delivery-draft-editor";

export const dynamic = "force-dynamic";

type DeliveryDraftEditorPageProps = {
  params: Promise<{ delivery: string }>;
  searchParams?: Promise<{ demo?: string | string[] }>;
};

/** The draft editor for one Delivery (PPY-9c6b89). The address names the Delivery's id, which holds `#`, so it is encoded. */
export default async function DeliveryDraftEditorPage({ params, searchParams }: DeliveryDraftEditorPageProps) {
  const { delivery } = await params;
  const resolved = await searchParams;
  const demoValue = Array.isArray(resolved?.demo) ? resolved?.demo[0] : resolved?.demo;
  return <DeliveryDraftEditor deliveryId={decodeURIComponent(delivery)} demo={demoValue === "1"} />;
}
