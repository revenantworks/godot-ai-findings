class_name BrokenBase
extends RefCounted
# Fails to compile on purpose: NoSuchClass is never declared. This is the "undeclared class"
# case, where the whole script is dropped.

var marker := 41


func helper() -> int:
	var thing := NoSuchClass.new()
	return thing.size()


func base_value() -> int:
	return marker + 1
