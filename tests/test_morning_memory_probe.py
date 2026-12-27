"""Synthetic-only tests for morning memory telemetry; no real providers or CDB."""
import ast
import copy
import json
import types
from datetime import datetime, date, timezone, timedelta
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "pipeline.py"
new = ast.parse(SOURCE.read_text(encoding="utf-8"))
NAME = "_morning_memory_probe"

def function(tree, name):
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)

def isolated(tree, name, env):
    node = copy.deepcopy(function(tree, name))
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    exec(compile(module, "<isolated>", "exec"), env)
    return env[name]

class RemoveProbes(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        if node.name == NAME:
            return None
        return self.generic_visit(node)

    def visit_Expr(self, node):
        call = node.value
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == NAME:
            return None
        return self.generic_visit(node)

class ProviderError(Exception):
    pass

def scenario(tree, mode):
    trace = []
    first = date(2030, 3, 10)
    last = first + timedelta(days=1)
    def row(id, year=2030, completed=True):
        return types.SimpleNamespace(id=id, scheduled_at=datetime(year, 1, 1, tzinfo=timezone.utc), is_completed=completed)
    class Provider:
        request_limit = 10
        historical_request_limit = 4
        def matches_for_day(self, tour, day, historical):
            trace.append(("discovery", tour, day, historical, self.request_limit))
            if mode == "past_error" and day == first and tour == "wta":
                raise ProviderError("synthetic past")
            if mode == "today_error" and day == last and tour == "atp":
                raise ProviderError("synthetic today")
            return [row(str(day)+tour), row("not_completed", completed=False)]
    class Store:
        def upload_bundle(self, paths, **kwargs):
            trace.append(("upload", tuple(map(str, paths)), kwargs))
            if mode == "upload_error":
                raise IOError("synthetic upload")
    def merge(existing, additions, *, day, tour):
        trace.append(("merge", tuple(x.id for x in existing), tuple(x.id for x in additions), day, tour))
        return list(existing)+list(additions), list(additions)
    def write(matches, directory, year):
        trace.append(("partition", tuple(x.id for x in matches), str(directory), year))
        if mode == "partition_error":
            raise IOError("synthetic partition")
        if mode == "removed":
            return None, True
        return directory / ("history-"+str(year)+".parquet"), False
    probes = []
    g = {"ProviderError":ProviderError, "_provider_event_id":lambda m:m.id,
         "_merge_refresh_batch_safely":merge, "sync_year_partition":write,
         "timezone":timezone, "timedelta":timedelta, "json":json,
         "print":lambda *a, **k:trace.append(("print",a)), NAME:probes.append}
    run = isolated(tree, "_refresh_history", g)
    provider = Provider()
    try:
        result = tuple(m.id for m in run(provider, [row("canonical",2029)], Path("/synthetic"), Store(), first, last))
        failure = None
    except Exception as e:
        result = None
        failure = (type(e).__name__, str(e))
    return (trace,result,failure,provider.request_limit,getattr(provider,"_tbt_skipped_history_days",None)),probes

class Checks(TestCase):
    def test_module_compiles_and_no_probe_call_at_import(self):
        compile(SOURCE.read_text(encoding="utf-8"), str(SOURCE), "exec")
        self.assertFalse(any(isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                             and isinstance(n.value.func, ast.Name) and n.value.func.id == NAME
                             for n in new.body))
        self.assertFalse(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                             and n.func.id == NAME
                             for n in ast.walk(function(new, "_optional_allowed"))))

    def test_all_call_arguments_are_unique_static_phase_names(self):
        calls = [node for node in ast.walk(new) if isinstance(node,ast.Call)
                 and isinstance(node.func,ast.Name) and node.func.id == NAME]
        self.assertEqual(len(calls),31)
        phases=[]
        for call in calls:
            self.assertEqual(len(call.args),1)
            self.assertFalse(call.keywords)
            self.assertIsInstance(call.args[0],ast.Constant)
            self.assertIsInstance(call.args[0].value,str)
            phases.append(call.args[0].value)
        self.assertEqual(len(phases),len(set(phases)))

    def test_exact_numeric_probe_and_no_other_procfs_fields(self):
        read=Mock(return_value="Name:\tSENSITIVE\nVmRSS:\t123456 kB\nVmHWM:\t234567 kB\n")
        output=Mock()
        fn=isolated(new,NAME,{"os":types.SimpleNamespace(getenv=lambda *a:"true"),"Path":lambda p:types.SimpleNamespace(read_text=read),"json":json,"print":output})
        self.assertIsNone(fn("fixed_phase"))
        self.assertEqual(json.loads(output.call_args.args[0]),{"morning_memory_probe":"fixed_phase","rss_kib":123456,"peak_kib":234567})
        self.assertEqual(output.call_args.kwargs,{"flush":True})

    def test_nonmorning_and_diagnostic_io_failures_are_inert(self):
        read=Mock(side_effect=OSError("private failure"))
        out=Mock()
        g={"os":types.SimpleNamespace(getenv=lambda *a:"false"),"Path":lambda p:types.SimpleNamespace(read_text=read),"json":json,"print":out}
        fn=isolated(new,NAME,g);self.assertIsNone(fn("fixed"));read.assert_not_called();out.assert_not_called()
        g["os"].getenv=lambda *a:"true"
        self.assertIsNone(fn("fixed"));out.assert_not_called()
        read.side_effect=None;read.return_value="VmRSS: invalid kB"
        self.assertIsNone(fn("fixed"));out.assert_not_called()
        read.return_value="VmRSS: 123 kB\nVmHWM: 234 kB"
        out.side_effect=OSError("synthetic stdout failure")
        self.assertIsNone(fn("fixed"))

    def test_success_and_failure_refresh_traces_identical(self):
        stripped = RemoveProbes().visit(copy.deepcopy(new))
        for mode in ("success","past_error","today_error","removed","partition_error","upload_error"):
            with self.subTest(mode=mode):
                left, before_probes = scenario(stripped,mode)
                right, probes = scenario(new,mode)
                self.assertEqual(left,right)
                self.assertFalse(before_probes)
                self.assertIn("history_provider_index_before",probes)
                self.assertIn("history_identity_merge_before",probes)
                if mode=="success":
                    self.assertIn("history_bundle_upload_after",probes)
                if mode=="upload_error":
                    self.assertIn("history_bundle_upload_before",probes)
                    self.assertNotIn("history_bundle_upload_after",probes)

