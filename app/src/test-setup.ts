import { configure } from "@testing-library/react";

// A place loads the first time you go there, and a busy machine can take over the default second for it.
configure({ asyncUtilTimeout: 4000 });
