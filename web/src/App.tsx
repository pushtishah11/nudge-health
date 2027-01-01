// The dashboard's pages, by address. Sign-in links open /sign-in#token=...,
// and links that delete an account open /delete-account#token=...
import { BrowserRouter, Route, Routes } from "react-router";

import { DeleteAccount } from "./pages/DeleteAccount";
import { Doctor } from "./pages/Doctor";
import { Labs } from "./pages/Labs";
import { NotFound } from "./pages/NotFound";
import { Patterns } from "./pages/Patterns";
import { Medicines } from "./pages/Medicines";
import { Periods } from "./pages/Periods";
import { Settings } from "./pages/Settings";
import { Setup } from "./pages/Setup";
import { SignIn } from "./pages/SignIn";
import { SignUp } from "./pages/SignUp";
import { Today } from "./pages/Today";
import { Trends } from "./pages/Trends";
import { SignedIn } from "./SignedIn";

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
      {/* Outside the gate: the emailed link is enough, signed in or not. */}
      <Route path="/delete-account" element={<DeleteAccount />} />
      {/* Everything here needs a signed-in person; SignedIn sends them where they belong. */}
      <Route element={<SignedIn />}>
        <Route path="/setup" element={<Setup />} />
        {/* Today is home: telling Nudge about the day is what people come for. */}
        <Route path="/" element={<Today />} />
        <Route path="/trends" element={<Trends />} />
        <Route path="/patterns" element={<Patterns />} />
        <Route path="/labs" element={<Labs />} />
        <Route path="/periods" element={<Periods />} />
        <Route path="/medicines" element={<Medicines />} />
        <Route path="/doctor" element={<Doctor />} />
        <Route path="/settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
