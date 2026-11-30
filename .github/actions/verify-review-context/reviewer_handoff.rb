# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES.
# SPDX-License-Identifier: Apache-2.0

require 'psych'

# Inspect YAML nodes as data, preserving GitHub's literal key and boolean spelling.
def fields(node)
  return {} unless node.is_a?(Psych::Nodes::Mapping)

  result = {}
  node.children.each_slice(2) do |key, value|
    return {} unless key.is_a?(Psych::Nodes::Scalar) && !result.key?(key.value)

    result[key.value] = value
  end
  result
end

documents = Psych.parse_stream(STDIN.read).children
workflow = documents.one? ? fields(documents.first.root) : {}
events = fields(workflow['on'])
job = fields(fields(workflow['jobs'])['suggest-reviewers'])
uses = job['uses']
protected_app = fields(job['with'])['protected-pr-app']
callee = %r{\ANVIDIA-NeMo/FW-CI-templates/\.github/workflows/_suggest_reviewers\.yml@[0-9a-f]{40}\z}
puts !!(events.key?('workflow_run') && !events.key?('push') &&
        uses.is_a?(Psych::Nodes::Scalar) && uses.value.match?(callee) &&
        protected_app.is_a?(Psych::Nodes::Scalar) && protected_app.plain &&
        protected_app.tag.nil? && protected_app.value == 'true')
