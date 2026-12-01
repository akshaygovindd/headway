import { Skeleton } from "@/components/ui";

// A role="status" region, not a heading: the streamed HTML of every page used to start with an h1
// "Loading" ahead of the page's own h1, which is what a crawler or a reader without JavaScript saw.
export default function Loading() {
  return <Skeleton />;
}
