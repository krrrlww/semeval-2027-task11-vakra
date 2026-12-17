"""ST2 harness registry. IBM's default factory stays intact for react."""

from agents.agent_interface import AgentInterface, AgentResponse
from langchain_core.messages import HumanMessage, ToolMessage


class DirectTools(AgentInterface):
    """Native function calls, sequential execution, no graph or shortlisting."""

    def __init__(self, llm, tools, max_iterations):
        self.model = llm.bind_tools(tools)
        self.tools = {tool.name: tool for tool in tools}
        self.rounds = max_iterations

    async def run(self, input):
        messages = [HumanMessage(content=input)]
        trace = [{"type": "HumanMessage", "content": input}]
        calls = []
        for _ in range(self.rounds):
            reply = await self.model.ainvoke(messages)
            messages.append(reply)
            trace.append(
                {
                    "type": "AIMessage",
                    "content": reply.content,
                    "tool_calls": reply.tool_calls,
                }
            )
            if reply.invalid_tool_calls:
                raise ValueError("Malformed tool request")
            if not reply.tool_calls:
                return AgentResponse(
                    content=reply.content, tool_calls=calls, trajectory=trace
                )
            for call in reply.tool_calls:
                name, args = call["name"], call["args"]
                result = await self.tools[name].ainvoke(args)
                observation = ToolMessage(
                    content=result, name=name, tool_call_id=call["id"]
                )
                messages.append(observation)
                calls.append(
                    {
                        "tool_name": name,
                        "arguments": args,
                        "result": observation.content,
                    }
                )
                trace.append(
                    {
                        "type": "ToolMessage",
                        "content": observation.content,
                        "tool_name": name,
                        "tool_call_id": call["id"],
                        "result": observation.content,
                    }
                )
        raise RuntimeError("No final answer within the model request budget")


def install(runner, name):
    if name == "react":
        return
    factories = {"direct": DirectTools}
    factory = factories[name]

    def create(capability_id, llm, tools, top_k_tools=0, max_iterations=5):
        if capability_id != 2:
            raise ValueError("This adapter supports ST2 only")
        return factory(llm=llm, tools=tools, max_iterations=max_iterations)

    runner._get_agent = create
