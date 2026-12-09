import Lake
open Lake DSL

package leanPropagation where
  version := v!"0.1.0"

/-- A single library rooted at `Main.lean`; `lake build` checks every theorem. -/
@[default_target]
lean_lib Main where
