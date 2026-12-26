// The dashboard's pages, by address. Sign-in links open /sign-in#token=...
import { BrowserRouter, Route, Routes } from "react-router";

import { Setup } from "./pages/Setup";
import { SignIn } from "./pages/SignIn";
import { SignUp } from "./pages/SignUp";

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}

// Apart from the router, so tests can start at any address.
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/sign-up" element={<SignUp />} />
      <Route path="/sign-in" element={<SignIn />} />
      <Route path="/setup" element={<Setup />} />
      <Route path="/" element={<Home />} />
    </Routes>
  );
}

// A placeholder until setup and the signed-in layout arrive.
function Home() {
  return (
    <main>
      <h1>Nudge</h1>
      <p>You're signed in.</p>
    </main>
  );
}
