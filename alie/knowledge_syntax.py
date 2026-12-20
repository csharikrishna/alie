"""Python syntax locations expressed as exact character spans, not line-only guesses."""
import ast
import re
from .common import ContractError


def python_tree(body):
    try:return ast.parse(body)
    except (SyntaxError,RecursionError):return None


def line_offsets(body):
    return [0]+[m.end() for m in re.finditer(r'\r\n|\r|\n',body)]


def node_start(body,starts,node):
    # AST columns count UTF-8 bytes, whereas stored chunk ranges count characters.
    start=starts[node.lineno-1]
    end=starts[node.lineno] if node.lineno<len(starts) else len(body)
    return start+len(body[start:end].encode('utf-8')[:node.col_offset].decode('utf-8'))


def node_end(body,starts,node):
    start=starts[node.end_lineno-1]
    end=starts[node.end_lineno] if node.end_lineno<len(starts) else len(body)
    return start+len(body[start:end].encode('utf-8')[:node.end_col_offset].decode('utf-8'))


def definition_span(body,starts,node):
    pos=node_start(body,starts,node)
    separator=r'(?:\s|\\(?:\r\n|\r|\n))+'
    m=re.match(r'(?:async'+separator+r')?(?:def|class)'+separator+r'([^\s(:\[\\]+)',body[pos:])
    if not m:raise ContractError('unsupported definition span')
    return pos+m.start(1),pos+m.end(1)


def reference_span(body,starts,node):
    if isinstance(node,ast.Attribute):
        end=node_end(body,starts,node)
        # Source spelling may be Unicode-normalized by the parser; use the
        # actual trailing identifier instead of assuming normalized length.
        match=re.search(r'[^\W\d]\w*\Z',body[node_start(body,starts,node):end])
        if match:return end-len(match.group()),end
    return node_start(body,starts,node),node_end(body,starts,node)
