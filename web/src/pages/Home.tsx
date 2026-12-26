// The first page after signing in. Check-ins, patterns and the doctor
// summary arrive here in the next steps.
import { useSignedIn } from "../SignedIn";

export function Home() {
  const { user } = useSignedIn();
  return (
    <main>
      <h1>{user.name ? `Hi, ${user.name}` : "Hi"}</h1>
      <p>Your check-ins, possible patterns and doctor summary will be here.</p>
    </main>
  );
}
