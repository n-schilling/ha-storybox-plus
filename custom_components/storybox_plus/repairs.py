"""The repair of what stays when the last account is removed (see leftovers)."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant

from . import leftovers
from .const import DOMAIN


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Return the flow of the one issue the integration raises."""
    return LeftoversFlow()


class LeftoversFlow(RepairsFlow):
    """Keep the library and the settings (the default), or delete them after a confirmation."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        """Say what is left and offer the two ways."""
        if self.hass.config_entries.async_entries(DOMAIN):
            return self.async_abort(reason="set_up_again")
        found = await leftovers.async_find(self.hass)
        return self.async_show_menu(
            step_id="init",
            menu_options=["keep", "delete"],
            description_placeholders=found.placeholders,
        )

    async def async_step_keep(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        """Leave everything as it is."""
        return self.async_create_entry(data={})

    async def async_step_delete(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Name exactly what goes, and delete it once confirmed."""
        if self.hass.config_entries.async_entries(DOMAIN):
            return self.async_abort(reason="set_up_again")
        if user_input is None:
            found = await leftovers.async_find(self.hass)
            return self.async_show_form(
                step_id="delete",
                data_schema=probatio.Schema({}),
                description_placeholders=found.placeholders,
            )
        await leftovers.async_delete(self.hass)
        return self.async_create_entry(data={})
