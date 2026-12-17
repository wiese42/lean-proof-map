/-
Dependency extractor. Writes nodes and edges as JSON following data/schema.md.

Usage: lake exe extract [--internal] [--no-exts] [--roots=A,B,...] <out.json> <Module> [<Module> ...]

Every visible declaration defined in one of the root modules (or their
submodules) becomes a node. The roots are the given modules, or the prefixes in
`--roots`. Visible declarations from other modules that those nodes use directly
are added as boundary nodes, but their own dependencies are not followed. With
`--internal`, edges to declarations outside the roots are left out (for large
projects on top of Mathlib, where they would be most of the file).
-/
import Lean

open Lean Meta

namespace Extract

inductive DepType where
  | statement
  | proof
  deriving BEq, Inhabited

def DepType.toJson : DepType → Json
  | .statement => Json.str "statement"
  | .proof => Json.str "proof"

/-- The name as written in source: private names lose their `_private.<Module>.0.` prefix. -/
def userName (n : Name) : Name := (privateToUserName? n).getD n

/-- `s` is `pre` followed by one or more digits, e.g. `match_1`. -/
def isNumbered (s pre : String) : Bool :=
  s.startsWith pre && s.length > pre.length && (s.toList.drop pre.length).all Char.isDigit

/-- Name components of generated helper declarations. -/
def auxComponents : List String :=
  ["eq_def", "induct", "mutual_induct", "inj", "injEq", "sizeOf_spec",
   "ctorIdx", "toCtorIdx", "noConfusionType", "below", "brecOn", "binductionOn",
   "ctorElim", "ctorElimType"]

/-- Purely name-based check for compiler-generated declarations. -/
def isAuxName : Name → Bool
  | .str p s =>
    s.startsWith "_" || isNumbered s "match_" || isNumbered s "proof_" || isNumbered s "eq_"
      || auxComponents.contains s || isAuxName p
  | .num _ _ => true
  | .anonymous => false

/-- Declarations that are left out of the graph; dependencies through them are
reattached to the visible declarations they reach. -/
def isAux (env : Environment) (n : Name) (ci : ConstantInfo) : Bool :=
  n.hasMacroScopes || isAuxName (userName n)
    || (match ci with | .recInfo _ | .quotInfo _ => true | _ => false)
    || isAuxRecursor env n || isNoConfusion env n
    || env.isProjectionFn n || isMatcherCore env n
    -- helpers nested under an instance, e.g. `instReprTree.repr` from `deriving Repr`
    || isInstanceCore env n.getPrefix

def kindOf (env : Environment) (n : Name) (ci : ConstantInfo) : String :=
  if isInstanceCore env n then "instance" else
  match ci with
  | .thmInfo _ => "theorem"
  | .defnInfo v => if v.hints.isAbbrev then "abbrev" else "def"
  | .opaqueInfo _ => "opaque"
  | .axiomInfo _ => "axiom"
  | .inductInfo _ =>
    if isClass env n then "class" else if isStructure env n then "structure" else "inductive"
  | .ctorInfo _ => "constructor"
  | .recInfo _ | .quotInfo _ => "def"  -- unreachable: these are auxiliary

def visible (env : Environment) (n : Name) : Bool :=
  match env.find? n with
  | some ci => !isAux env n ci
  | none => false

def valueOf? : ConstantInfo → Option Expr
  | .thmInfo v => some v.value
  | .defnInfo v => some v.value
  | .opaqueInfo v => some v.value
  | _ => none

def ctorsOf (env : Environment) (n : Name) : List Name :=
  match env.find? n with
  | some (.inductInfo v) => v.ctors
  | _ => []

/-- Direct dependencies as (statement, proof, names that must not become targets).
An inductive type's statement includes its constructors' types; its own
mutual block and constructors are excluded so the graph stays acyclic. -/
def directDeps (env : Environment) (n : Name) (ci : ConstantInfo) :
    Array Name × Array Name × Std.HashSet Name :=
  match ci with
  | .inductInfo v =>
    let block := v.all.foldl
      (fun s i => (ctorsOf env i).foldl (·.insert ·) (s.insert i)) ({} : Std.HashSet Name)
    let stmt := v.ctors.foldl
      (fun acc c => match env.find? c with
        | some cci => acc ++ cci.type.getUsedConstants
        | none => acc)
      ci.type.getUsedConstants
    (stmt, #[], block)
  | _ =>
    let prf := match valueOf? ci with
      | some v => v.getUsedConstants
      | none => #[]
    (ci.type.getUsedConstants, prf, ({} : Std.HashSet Name).insert n)

abbrev Cache := Std.HashMap Name (Array Name)

/-- Visible declarations reachable from the auxiliary declaration `n` through
auxiliary declarations only. -/
partial def expand (env : Environment) (visiting : Std.HashSet Name) (n : Name) :
    StateM Cache (Array Name) := do
  if let some r := (← get)[n]? then return r
  let some ci := env.find? n | return #[]
  let deps := ci.type.getUsedConstants ++ ((valueOf? ci).map (·.getUsedConstants)).getD #[]
  let visiting := visiting.insert n
  let mut out : Std.HashSet Name := {}
  for d in deps do
    if visiting.contains d then continue
    if visible env d then
      out := out.insert d
    else
      for x in (← expand env visiting d) do
        out := out.insert x
  let r := out.toArray
  modify (·.insert n r)
  return r

def moduleOf (env : Environment) (n : Name) : Name :=
  match env.getModuleIdxFor? n with
  | some i => env.header.moduleNames[i.toNat]!
  | none => env.mainModule

def nameStr (n : Name) : String := (userName n).toString

def nodeJson (env : Environment) (n : Name) : Json :=
  let u := userName n
  let ns := if u.getPrefix.isAnonymous then "" else u.getPrefix.toString
  let kind := match env.find? n with
    | some ci => kindOf env n ci
    | none => "def"
  Json.mkObj [
    ("id", Json.str u.toString),
    ("kind", Json.str kind),
    ("module", Json.str (moduleOf env n).toString),
    ("namespace", Json.str ns)]

/-- Returns the node and edge arrays, sorted for stable output. -/
def extract (env : Environment) (roots : Array Name) (internal := false) :
    Array Json × Array Json := Id.run do
  let inRoots (n : Name) := roots.any (·.isPrefixOf (moduleOf env n))
  let mut cache : Cache := {}
  let mut nodes : Std.HashSet Name := {}
  let mut edges : Std.HashMap (Name × Name) DepType := {}
  for (n, ci) in env.constants.toList do
    unless inRoots n && visible env n do continue
    nodes := nodes.insert n
    let (stmt, prf, skip) := directDeps env n ci
    -- statement first, so a target used in both keeps the "statement" type
    for (deps, ty) in [(stmt, DepType.statement), (prf, DepType.proof)] do
      for d in deps do
        let mut targets := #[d]
        unless visible env d do
          let (r, c) := Id.run ((expand env {} d).run cache)
          cache := c
          targets := r
        for t in targets do
          if t == n || skip.contains t || edges.contains (n, t) then continue
          if internal && !inRoots t then continue
          edges := edges.insert (n, t) ty
          nodes := nodes.insert t
  let nodeArr := nodes.toArray.qsort (fun a b => nameStr a < nameStr b)
  let edgeArr := edges.toArray
    |>.map (fun ((s, t), ty) => (nameStr s, nameStr t, ty))
    |>.qsort (fun a b => a.1 < b.1 || (a.1 == b.1 && a.2.1 < b.2.1))
  (nodeArr.map (nodeJson env),
   edgeArr.map fun (s, t, ty) =>
     Json.mkObj [("source", Json.str s), ("target", Json.str t), ("type", ty.toJson)])

end Extract

def main (args : List String) : IO UInt32 := do
  let internal := args.contains "--internal"
  let rootsArg := args.find? (·.startsWith "--roots=")
  match args.filter (!·.startsWith "--") with
  | out :: mods@(_ :: _) =>
    let imports := mods.toArray.map String.toName
    let roots := match rootsArg with
      | some r => (((r.splitOn "=")[1]?.getD "").splitOn ",").toArray.map String.toName
      | none => imports
    initSearchPath (← findSysroot)
    -- loadExts is needed so attribute-based extensions (instances, ...) are populated.
    -- `--no-exts` is a fallback if running the imported modules' initializers fails; then
    -- instances are not recognized as such.
    let loadExts := !args.contains "--no-exts"
    if loadExts then unsafe enableInitializersExecution
    let env ← importModules (imports.map fun r => ({ module := r } : Import)) {} (loadExts := loadExts)
    let (nodes, edges) := Extract.extract env roots internal
    let date ← IO.Process.output { cmd := "date", args := #["-u", "+%Y-%m-%dT%H:%M:%SZ"] }
    let json := Json.mkObj [
      ("version", toJson (1 : Nat)),
      ("meta", Json.mkObj [
        ("leanVersion", toJson Lean.versionString),
        ("roots", toJson (roots.map toString)),
        ("generatedAt", toJson ("".intercalate (date.stdout.splitOn "\n")))]),
      ("nodes", Json.arr nodes),
      ("edges", Json.arr edges)]
    if let some dir := (System.FilePath.mk out).parent then
      IO.FS.createDirAll dir
    -- compact output for large graphs
    IO.FS.writeFile out ((if nodes.size > 5000 then json.compress else json.pretty) ++ "\n")
    IO.println s!"wrote {nodes.size} nodes, {edges.size} edges to {out}"
    return 0
  | _ =>
    IO.eprintln "usage: lake exe extract [--internal] [--no-exts] [--roots=A,B,...] <out.json> <Module> [<Module> ...]"
    return 1
