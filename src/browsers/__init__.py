"""On-demand browsers and Linux desktops for people and AI agents.

Modules, each also a container entry point (`python3 -m browsers.<name>`):
  manager      the page + JSON API that creates, lists and deletes instances
  files        the per-instance file drop (:8000/files/)
  desktop_mcp  the per-desktop MCP server that bridges Pelorus screen control

Standard library only: nothing to install, and every file reads on its own.
"""
